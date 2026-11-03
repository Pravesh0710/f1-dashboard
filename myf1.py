from flask import Flask, render_template
import fastf1
import pandas as pd
import requests
from flask_caching import Cache
import os



app = Flask(__name__)

# Configured FileSystemCache so cache persists across app restarts
cache = Cache(app, config={
    'CACHE_TYPE': 'FileSystemCache',
    'CACHE_DIR': 'flask_cache',
    'CACHE_DEFAULT_TIMEOUT': 300
})

# Automatically create the cache folder if it does not exist
cache_dir = 'fastf1_cache'
if not os.path.exists(cache_dir):
    os.makedirs(cache_dir)

fastf1.Cache.enable_cache(cache_dir)
# Enable FastF1 disk cache in a directory named 'fastf1_cache'
fastf1.Cache.enable_cache('fastf1_cache')


def get_podium():
    """Fetch top 3 driver standings with network timeout protection."""
    try:
        url = "https://api.jolpi.ca/ergast/f1/current/driverStandings.json"
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
        return data["MRData"]["StandingsTable"]["StandingsLists"][0]["DriverStandings"][:3]
    except Exception as e:
        print(f"Error fetching podium standings: {e}")
        return []


def get_next_race():
    """Retrieve details for the upcoming scheduled race."""
    try:
        schedule = fastf1.get_event_schedule(2026)
        now = pd.Timestamp.now()
        upcoming = schedule[schedule['EventDate'] > now]

        if upcoming.empty:
            # Fallback to the last event if season has finished
            next_race = schedule.iloc[-1]
        else:
            next_race = upcoming.iloc[0]

        return (
            next_race['EventName'],
            next_race["EventDate"].isoformat(),
            next_race['Location'],
            next_race['Country']
        )
    except Exception as e:
        print(f"Error fetching schedule: {e}")
        return ("TBD Race", "2026-01-01T00:00:00", "Unknown Location", "Unknown Country")


def get_last_race_podium():
    """Retrieve top 3 drivers from the most recently completed race without loading heavy telemetry."""
    try:
        schedule = fastf1.get_event_schedule(2026)
        now = pd.Timestamp.now()
        past_races = schedule[schedule['EventDate'] < now]

        if past_races.empty:
            return None, "No Recent Race"

        # Try up to the last 2 completed races in case data is pending for the latest
        for i in range(1, min(3, len(past_races) + 1)):
            last_race = past_races.iloc[-i]
            try:
                race = fastf1.get_session(2026, last_race["EventName"], 'R')
                # Load ONLY race results - skip telemetry and laps for maximum speed
                race.load(laps=False, telemetry=False, weather=False)
                
                results = race.results.head(3)
                if results.empty:
                    continue

                podium = [{'name': driver["FullName"], 'team': driver['TeamName']} for _, driver in results.iterrows()]
                return podium, last_race["EventName"]
            except Exception as e:
                print(f"Error loading race session for {last_race['EventName']}: {e}")

        return None, "N/A"
    except Exception as e:
        print(f"Error in get_last_race_podium: {e}")
        return None, "N/A"


@app.route("/")
@cache.cached(timeout=300)
def home():
    podium = get_podium()
    last_podium, last_race_name = get_last_race_podium()
    race_name, race_date, location, country = get_next_race()
    
    return render_template(
        "main.html",
        race_name=race_name,
        race_date=race_date,
        podium=podium,
        last_podium=last_podium,
        last_race_name=last_race_name,
        location=location,
        country=country
    )


def get_driver():
    try:
        url = "https://api.jolpi.ca/ergast/f1/current/driverStandings.json"
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
        return data["MRData"]["StandingsTable"]["StandingsLists"][0]["DriverStandings"]
    except Exception as e:
        print(f"Error fetching drivers: {e}")
        return []


@app.route("/Drivers")
@cache.cached(timeout=300)
def Drivers():
    drivers = get_driver()
    # Match the template filename case (Driver.html vs drivers.html based on your project files)
    return render_template("Drivers.html", drivers=drivers)


def get_teams():
    try:
        url = "https://api.jolpi.ca/ergast/f1/current/constructorstandings.json"
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
        return data["MRData"]["StandingsTable"]["StandingsLists"][0]["ConstructorStandings"]
    except Exception as e:
        print(f"Error fetching teams: {e}")
        return []


@app.route("/Teams")
@cache.cached(timeout=300)
def Teams():
    teams = get_teams()
    return render_template("Teams.html", teams=teams)


@app.route("/Schedule")
@cache.cached(timeout=600)
def Schedule():
    """Added missing Schedule route referenced in navigation menus."""
    try:
        schedule_df = fastf1.get_event_schedule(2026)
        races = schedule_df[['RoundNumber', 'EventName', 'Location', 'Country', 'EventDate']].to_dict('records')
    except Exception as e:
        print(f"Error fetching schedule: {e}")
        races = []
        
    return render_template("schedule.html", races=races)


if __name__ == "__main__":
    app.run(debug=True)