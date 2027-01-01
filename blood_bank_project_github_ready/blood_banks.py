"""Blood bank directory helpers: Haversine distance + starter GPS data.

NOTE ON THE SEED DATA
The coordinates below are *starter / sample* values (hospital-level accuracy, a few
hundred metres at best). Names, phones and most coordinates come from the public
e-Rakt Kosh directory (via publicservicesmap.in); the Chandigarh/Mohali ones are
approximate hospital locations. Before the final demo, correct them from the
"Blood Bank Locator" page (admin/doctor: click the map to set exact lat/lng).
"""
import math

# (name, city, address, phone, latitude, longitude)
SEED_BANKS = [
    ('Gupta Hospital Blood Bank', 'Bathinda', 'Power House Road, Bathinda', '7015534171', 30.207410, 74.950060),
    ('Punjab Cancer Care & Multispeciality Hospital Blood Bank', 'Bathinda',
     'Goniana Road, Near Tinkoni, Bathinda', '8558020999', 30.206791, 74.946370),
    ('Gurdev Hospital Blood Centre', 'Ludhiana', 'Ferozepur Road, Ludhiana', '7973407161', 30.909016, 75.851601),
    ('Corporate Hospital Blood Centre', 'Amritsar', 'Batala Road, Amritsar', '8199021154', 31.640820, 74.875800),
    ('PGIMER Blood Bank', 'Chandigarh', 'Sector 12, Chandigarh', '', 30.764900, 76.776600),
    ('GMCH-32 Blood Bank', 'Chandigarh', 'Sector 32, Chandigarh', '', 30.705900, 76.774200),
    ('Fortis Hospital Mohali Blood Bank', 'Mohali', 'Sector 62, Phase VIII, Mohali', '01725096222', 30.693400, 76.736700),
]


def haversine_km(lat1, lng1, lat2, lng2):
    """Great-circle distance in kilometres."""
    r = 6371.0088
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lng2) - float(lng1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
