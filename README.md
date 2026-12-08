# T5 – Caching și accelerarea accesului la date cu Redis

**StayFinder** este o platformă simplă de căutare a cazărilor (setul de date `sample_airbnb` din MongoDB Atlas), cu Redis ca nivel de cache între aplicație și baza de date.

## Pornire

Necesită Python 3.11+, Docker Desktop și un cluster MongoDB Atlas cu `sample_airbnb` încărcat.

```powershell
docker compose up -d
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env   
python src/cache_aside.py
```

## Rezultate

![Rezultate cache-aside](docs/screenshots/1.png)

Fără cache: 42 ms / anunț · Cu cache: 0.77 ms / anunț · ~54× mai rapid

## Write-through

```powershell
python src/write_through.py
```

La write-through, orice modificare (de exemplu prețul unui anunț) se scrie **în același timp** în MongoDB și în Redis. Scriem întâi în MongoDB, care e sursa de adevăr, și abia apoi în Redis. Așa, dacă scrierea în baza de date eșuează, cache-ul nu ajunge să conțină o valoare care nu există de fapt. Aici anunțurile sunt ținute în Redis ca **Hash** (câte un câmp pentru nume, preț, capacitate, oraș și notă), cu TTL de 300 s.

Demonstrația compară două moduri de a modifica prețul:

| Modificare | Ce rămâne în cache după modificare |
|---|---|
| Naivă (doar în MongoDB) | prețul **vechi**: date învechite, până expiră TTL-ul |
| Write-through (MongoDB + Redis) | prețul **nou**: citirea e tot HIT, dar corectă |

Prețul celui care scrie: fiecare scriere face un drum în plus, până la Redis. Prețul original al anunțului de test e pus la loc la finalul rulării.

## Arhitectură

![Arhitectura](docs/diagrams/arhitectura.drawio.png)