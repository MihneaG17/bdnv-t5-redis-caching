import time
from decimal import Decimal

from bson.decimal128 import Decimal128
from pymongo import ReturnDocument

from config import CACHE_TTL_SECONDS, get_mongo_collection, get_redis

r = get_redis()
listings = get_mongo_collection()

PROIECTIE = {
    "name": 1,
    "property_type": 1,
    "price": 1,
    "accommodates": 1,
    "address.market": 1,
    "review_scores.review_scores_rating": 1,
}


def cheie(listing_id: str) -> str:
    return f"anunt:{listing_id}"


def ca_fisa(doc: dict) -> dict:
    fisa = {
        "name": doc.get("name"),
        "property_type": doc.get("property_type"),
        "price": doc.get("price"),
        "accommodates": doc.get("accommodates"),
        "market": doc.get("address", {}).get("market"),
        "rating": doc.get("review_scores", {}).get("review_scores_rating"),
    }
    return {camp: str(valoare) for camp, valoare in fisa.items() if valoare is not None}


def salveaza_in_cache(listing_id: str, fisa: dict) -> None:
    key = cheie(listing_id)
    pipe = r.pipeline()
    pipe.delete(key)
    pipe.hset(key, mapping=fisa)
    pipe.expire(key, CACHE_TTL_SECONDS)
    pipe.execute()


def citeste_anunt(listing_id: str):
    fisa = r.hgetall(cheie(listing_id))
    if fisa:
        return fisa, "HIT"

    doc = listings.find_one({"_id": listing_id}, PROIECTIE)
    if doc is None:
        return None, "MISS"
    fisa = ca_fisa(doc)
    salveaza_in_cache(listing_id, fisa)
    return fisa, "MISS"


def ca_pret(pret) -> Decimal128:
    return Decimal128(Decimal(str(pret)).quantize(Decimal("0.01")))


def actualizeaza_pret_naiv(listing_id: str, pret) -> None:
    listings.update_one({"_id": listing_id}, {"$set": {"price": ca_pret(pret)}})


def actualizeaza_pret_write_through(listing_id: str, pret) -> dict:
    doc = listings.find_one_and_update(
        {"_id": listing_id},
        {"$set": {"price": ca_pret(pret)}},
        projection=PROIECTIE,
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        raise KeyError(f"Anunțul {listing_id} nu există")
    fisa = ca_fisa(doc)
    salveaza_in_cache(listing_id, fisa)
    return fisa


def pret_in_mongo(listing_id: str) -> str:
    return str(listings.find_one({"_id": listing_id}, {"price": 1})["price"])


def timp_mediu_ms(functie, listing_id: str, preturi) -> float:
    start = time.perf_counter()
    for pret in preturi:
        functie(listing_id, pret)
    return (time.perf_counter() - start) / len(preturi) * 1000


if __name__ == "__main__":
    anunt = listings.find_one({"address.market": "Porto"}, {"_id": 1, "price": 1})
    listing_id = anunt["_id"]
    pret_original = Decimal(str(anunt["price"]))
    r.delete(cheie(listing_id))

    try:
        print(f"Anunț de test: {listing_id}, preț original {pret_original}\n")

        fisa, sursa = citeste_anunt(listing_id)
        print(f"Citire 1: {sursa:4}  preț în cache = {fisa['price']}")
        fisa, sursa = citeste_anunt(listing_id)
        print(f"Citire 2: {sursa:4}  preț în cache = {fisa['price']}")

        print("\n--- A) Modificare NAIVĂ (doar în MongoDB) ---")
        pret_a = pret_original + 10
        actualizeaza_pret_naiv(listing_id, pret_a)
        fisa, sursa = citeste_anunt(listing_id)
        print(f"MongoDB are prețul {pret_in_mongo(listing_id)}")
        print(f"Citire:   {sursa:4}  preț în cache = {fisa['price']}   <-- DATE ÎNVECHITE")

        print("\n--- B) Modificare WRITE-THROUGH (MongoDB + Redis) ---")
        pret_b = pret_original + 20
        actualizeaza_pret_write_through(listing_id, pret_b)
        fisa, sursa = citeste_anunt(listing_id)
        print(f"MongoDB are prețul {pret_in_mongo(listing_id)}")
        print(f"Citire:   {sursa:4}  preț în cache = {fisa['price']}   <-- CORECT, și tot din cache")

        print("\n--- Costul scrierii (10 modificări, medie) ---")
        preturi = [pret_original + i for i in range(1, 11)]
        t_naiv = timp_mediu_ms(actualizeaza_pret_naiv, listing_id, preturi)
        t_wt = timp_mediu_ms(actualizeaza_pret_write_through, listing_id, preturi)
        print(f"Doar MongoDB:            {t_naiv:7.2f} ms / scriere")
        print(f"Write-through (+ Redis): {t_wt:7.2f} ms / scriere")
        print("Scrierea devine puțin mai lentă, dar citirile rămân rapide și corecte.")

        print(f"\nTTL rămas pentru {cheie(listing_id)}: {r.ttl(cheie(listing_id))} secunde")
    finally:
        listings.update_one({"_id": listing_id}, {"$set": {"price": ca_pret(pret_original)}})
        r.delete(cheie(listing_id))
        print(f"\nPrețul original ({pret_original}) a fost pus la loc în MongoDB.")
