import os
import requests
import pandas as pd
import fastf1
from flask import Flask, render_template
from flask_caching import Cache

from fallback_data import FALLBACK_DRIVERS, FALLBACK_CONSTRUCTORS

app = Flask(__name__)

# Configured FileSystemCache so cache persists across app restarts
cache = Cache(app, config={
    'CACHE_TYPE': 'FileSystemCache',
    'CACHE_DIR': 'flask_cache',
    'CACHE_DEFAULT_TIMEOUT': 300
})

# Automatically create the fastf1 cache folder if it does not exist
cache_dir = 'fastf1_cache'
if not os.path.exists(cache_dir):
    os.makedirs(cache_dir)

try:
    fastf1.Cache.enable_cache(cache_dir)
except Exception as e:
    print(f"FastF1 cache initialization: {e}")

_cached_last_race_podium = None


def get_podium():
    """Fetch top 3 driver standings with network timeout protection and local fallback."""
    try:
        url = "https://api.jolpi.ca/ergast/f1/current/driverStandings.json"
        response = requests.get(url, timeout=4)
        response.raise_for_status()
        data = response.json()
        standings = data.get("MRData", {}).get("StandingsTable", {}).get("StandingsLists", [])
        if standings and "DriverStandings" in standings[0]:
            return standings[0]["DriverStandings"][:3]
    except Exception as e:
        print(f"Live podium standings fetch unavailable ({e}); using fallback data.")
    return FALLBACK_DRIVERS[:3]


def get_next_race():
    """Retrieve details for the upcoming scheduled championship race."""
    try:
        schedule = fastf1.get_event_schedule(2026)
        now = pd.Timestamp.now()
        # Look for upcoming races (excluding pre-season testing where RoundNumber == 0)
        upcoming = schedule[(schedule['EventDate'] > now) & (schedule['RoundNumber'] > 0)]

        if upcoming.empty:
            # Fallback to the last championship event if season has finished
            championship_races = schedule[schedule['RoundNumber'] > 0]
            next_race = championship_races.iloc[-1] if not championship_races.empty else schedule.iloc[-1]
        else:
            next_race = upcoming.iloc[0]

        event_date = next_race["EventDate"]
        date_iso = event_date.isoformat() if hasattr(event_date, "isoformat") else str(event_date)

        return (
            next_race['EventName'],
            date_iso,
            next_race['Location'],
            next_race['Country']
        )
    except Exception as e:
        print(f"Error fetching schedule: {e}")
        return ("Qatar Grand Prix", "2026-11-29T00:00:00", "Lusail", "Qatar")


def get_last_race_podium():
    """Retrieve top 3 drivers from the most recently completed race without loading heavy telemetry."""
    global _cached_last_race_podium
    if _cached_last_race_podium is not None:
        return _cached_last_race_podium

    try:
        schedule = fastf1.get_event_schedule(2026)
        now = pd.Timestamp.now()
        past_races = schedule[(schedule['EventDate'] < now) & (schedule['RoundNumber'] > 0)]

        if past_races.empty:
            return None, "No Recent Race"

        # Check up to the last 10 completed races to find one with available results
        for i in range(1, min(10, len(past_races) + 1)):
            last_race = past_races.iloc[-i]
            event_name = last_race["EventName"]
            try:
                race = fastf1.get_session(2026, event_name, 'R')
                # Load only basic results - skip heavy telemetry and laps for maximum speed
                race.load(laps=False, telemetry=False, weather=False, messages=False)

                results = race.results.head(3)
                if results is not None and not results.empty:
                    podium = [{'name': driver["FullName"], 'team': driver['TeamName']} for _, driver in results.iterrows()]
                    _cached_last_race_podium = (podium, event_name)
                    return _cached_last_race_podium
            except Exception as e:
                print(f"Info: Could not load results for {event_name}: {e}")

        return None, "N/A"
    except Exception as e:
        print(f"Error in get_last_race_podium: {e}")
        return None, "N/A"


def get_driver():
    """Fetch current driver standings with fallback support."""
    try:
        url = "https://api.jolpi.ca/ergast/f1/current/driverStandings.json"
        response = requests.get(url, timeout=4)
        response.raise_for_status()
        data = response.json()
        standings = data.get("MRData", {}).get("StandingsTable", {}).get("StandingsLists", [])
        if standings and "DriverStandings" in standings[0]:
            return standings[0]["DriverStandings"]
    except Exception as e:
        print(f"Live drivers fetch unavailable ({e}); using fallback data.")
    return FALLBACK_DRIVERS


def get_teams():
    """Fetch current constructor standings with fallback support."""
    try:
        url = "https://api.jolpi.ca/ergast/f1/current/constructorStandings.json"
        response = requests.get(url, timeout=4)
        response.raise_for_status()
        data = response.json()
        standings = data.get("MRData", {}).get("StandingsTable", {}).get("StandingsLists", [])
        if standings and "ConstructorStandings" in standings[0]:
            return standings[0]["ConstructorStandings"]
    except Exception as e:
        print(f"Live teams fetch unavailable ({e}); using fallback data.")
    return FALLBACK_CONSTRUCTORS


def get_track_image(race_name, location, country):
    """Resolve the static track image path for the given race."""
    location_dir = os.path.join(app.static_folder, 'Location')
    if not os.path.isdir(location_dir):
        return 'Location/Belgain.webp'

    # Known filename mappings (including existing filenames/typos)
    known_aliases = {
        'abu dhabi': 'abu_dhabi.jpg',
        'yas marina': 'abu_dhabi.jpg',
        'united arab emirates': 'abu_dhabi.jpg',
        'austria': 'austria.jpg',
        'austrian': 'austria.jpg',
        'spielberg': 'austria.jpg',
        'barcelona': 'barcelona.avif',
        'belgium': 'Belgain.webp',
        'belgian': 'Belgain.webp',
        'spa-francorchamps': 'Belgain.webp',
        'monaco': 'monaco.jpeg',
        'monte carlo': 'monaco.jpeg',
    }

    candidates = [
        (race_name or '').lower(),
        (location or '').lower(),
        (country or '').lower(),
    ]

    files = os.listdir(location_dir)
    files_lower = {f.lower(): f for f in files}

    for candidate in candidates:
        for key, filename in known_aliases.items():
            if key in candidate and filename.lower() in files_lower:
                return f"Location/{files_lower[filename.lower()]}"

    # Fallback: match any image filename stem against race_name, location, or country
    for f in files:
        stem = os.path.splitext(f)[0].lower().replace('_', ' ').replace('-', ' ')
        if any(stem in c or c in stem for c in candidates if c):
            return f"Location/{f}"

    return 'Location/Belgain.webp'


@app.route("/")
@cache.cached(timeout=300)
def home():
    podium = get_podium()
    last_podium, last_race_name = get_last_race_podium()
    race_name, race_date, location, country = get_next_race()
    track_image = get_track_image(race_name, location, country)

    return render_template(
        "main.html",
        race_name=race_name,
        race_date=race_date,
        podium=podium,
        last_podium=last_podium,
        last_race_name=last_race_name,
        location=location,
        country=country,
        track_image=track_image
    )


@app.route("/Drivers")
@app.route("/drivers")
@cache.cached(timeout=300)
def Drivers():
    drivers = get_driver()
    return render_template("Drivers.html", drivers=drivers)


@app.route("/Teams")
@app.route("/teams")
@cache.cached(timeout=300)
def Teams():
    teams = get_teams()
    return render_template("Teams.html", teams=teams)


@app.route("/Schedule")
@app.route("/schedule")
@cache.cached(timeout=600)
def Schedule():
    """Display the full season race schedule."""
    try:
        schedule_df = fastf1.get_event_schedule(2026)
        now = pd.Timestamp.now()
        races = []
        next_found = False

        for _, row in schedule_df.iterrows():
            round_num = row['RoundNumber']
            name = row['EventName']
            location = row['Location']
            country = row['Country']
            event_date = row['EventDate']

            if round_num == 0:
                round_str = "Testing"
            else:
                round_str = f"Round {round_num}"

            is_past = event_date < now
            is_next = False
            if not is_past and round_num > 0 and not next_found:
                is_next = True
                next_found = True

            date_str = event_date.strftime('%B %d, %Y') if pd.notnull(event_date) else 'TBA'

            races.append({
                'round': round_str,
                'name': name,
                'location': location,
                'country': country,
                'date': date_str,
                'is_past': is_past,
                'is_next': is_next
            })
    except Exception as e:
        print(f"Error fetching schedule: {e}")
        races = []

    return render_template("schedule.html", races=races)


if __name__ == "__main__":
    app.run(debug=True)
