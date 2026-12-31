"""Reference data for the simulated bank. City coordinates are approximate public geography."""
import pandas as pd

CITIES = pd.DataFrame(
    [
        ("Karachi", "PK", 24.86, 67.01), ("Lahore", "PK", 31.55, 74.34), ("Islamabad", "PK", 33.68, 73.05),
        ("Dubai", "AE", 25.20, 55.27), ("Riyadh", "SA", 24.71, 46.68), ("Istanbul", "TR", 41.01, 28.98),
        ("London", "GB", 51.51, -0.13), ("Manchester", "GB", 53.48, -2.24), ("Paris", "FR", 48.86, 2.35),
        ("Madrid", "ES", 40.42, -3.70), ("Berlin", "DE", 52.52, 13.41), ("Munich", "DE", 48.14, 11.58),
        ("Rome", "IT", 41.90, 12.50), ("Amsterdam", "NL", 52.37, 4.90), ("New York", "US", 40.71, -74.01),
        ("Chicago", "US", 41.88, -87.63), ("Houston", "US", 29.76, -95.37), ("Toronto", "CA", 43.65, -79.38),
        ("Sao Paulo", "BR", -23.55, -46.63), ("Lagos", "NG", 6.52, 3.38), ("Nairobi", "KE", -1.29, 36.82),
        ("Singapore", "SG", 1.35, 103.82), ("Kuala Lumpur", "MY", 3.14, 101.69), ("Tokyo", "JP", 35.68, 139.69),
        ("Sydney", "AU", -33.87, 151.21),
    ],
    columns=["city", "country", "latitude", "longitude"],
)

# category, typical amount, share of purchases, share online
CATEGORIES = pd.DataFrame(
    [
        ("grocery", 38, 0.26, 0.10), ("fuel", 45, 0.10, 0.00), ("restaurant", 27, 0.17, 0.15),
        ("transport", 11, 0.12, 0.30), ("pharmacy", 24, 0.06, 0.10), ("clothing", 62, 0.07, 0.45),
        ("electronics", 210, 0.03, 0.60), ("travel", 320, 0.02, 0.85), ("entertainment", 22, 0.07, 0.70),
        ("health", 75, 0.03, 0.10), ("home", 95, 0.04, 0.35), ("gaming", 18, 0.02, 1.00),
        ("jewellery", 380, 0.005, 0.30), ("digital_goods", 14, 0.005, 1.00),
    ],
    columns=["category", "typical_amount", "share", "online_share"],
)
