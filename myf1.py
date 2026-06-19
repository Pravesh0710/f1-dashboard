from flask import Flask,render_template
import fastf1
from fastf1.plotting import get_team_color;
import pandas as pd
from datetime import datetime
import requests
from flask_caching import Cache


app=Flask(__name__)

cache=Cache(app, config={'CACHE_TYPE':'SimpleCache'})

def get_podium():
    url="https://api.jolpi.ca/ergast/f1/current/driverStandings.json"
    data=requests.get(url).json()
    standings=data["MRData"]["StandingsTable"]["StandingsLists"][0]["DriverStandings"][:3]
    return standings

def get_next_race():
    sechdule=fastf1.get_event_schedule(2026)
    now=pd.Timestamp.now()
    next_race=sechdule[sechdule['EventDate']>now].iloc[0]
    return(
        next_race['EventName'],
        next_race["EventDate"].isoformat(),
        next_race['Location'],
        next_race['Country']
         )


def get_last_race_podium():
    sechdule=fastf1.get_event_schedule(2026)
    now=pd.Timestamp.now()
    last_race=sechdule[sechdule['EventDate']<now].iloc[-1]
    race=fastf1.get_session(2026,last_race["EventName"],'R')
    race.load()
    results=race.results.head(3)
    if results.empty:
         return None
    podium=[]
    for _,driver in results.iterrows():
         podium.append({'name':driver["FullName"],'team':driver['TeamName']})
    return podium,last_race["EventName"]



@app.route("/")

def home():
        podium=get_podium()
        last_podium,last_race_name=get_last_race_podium()
        race_name,race_date,location,country=get_next_race()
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




@cache.cached(timeout=300)

def get_driver():
    url="https://api.jolpi.ca/ergast/f1/current/driverStandings.json"
    data=requests.get(url).json()
    return data["MRData"]["StandingsTable"]["StandingsLists"][0]["DriverStandings"]


@app.route("/Drivers")
def Drivers():
     drivers=get_driver()
     return render_template("drivers.html",drivers=drivers)



if __name__=="__main__":
    app.run(debug=True)