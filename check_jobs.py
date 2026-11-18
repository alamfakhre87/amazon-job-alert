"""Amazon UK job alert bot.

Checks jobsatamazon.co.uk for jobs within RADIUS_MILES of Bolton and sends a
phone alarm through ntfy.sh when a NEW part-time job appears.

Env vars:
  NTFY_TOPIC   - your secret ntfy topic name (required to send alerts)
  ONLY_PART_TIME - "1" (default) = only part-time jobs, "0" = all jobs
  TEST_ALERT   - "1" = send a test notification and exit
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://www.jobsatamazon.co.uk/graphql"
LAT, LNG = 53.5769, -2.4282  # Bolton
RADIUS_MILES = 30
SEEN_FILE = Path(__file__).with_name("seen_jobs.json")
APPLY_URL = "https://www.jobsatamazon.co.uk/app#/jobDetail?jobId={}&locale=en-GB"

QUERY = """query searchJobCardsByLocation($searchJobRequest: SearchJobRequest!) {
  searchJobCardsByLocation(searchJobRequest: $searchJobRequest) {
    nextToken
    jobCards { jobId jobTitle jobType employmentType city locationName
      totalPayRateMin totalPayRateMax distance scheduleCount currencyCode }
  }
}"""


def fetch_jobs():
    req = {
        "locale": "en-GB",
        "country": "United Kingdom",
        "pageSize": 100,
        "geoQueryClause": {"lat": LAT, "lng": LNG, "unit": "mi", "distance": RADIUS_MILES},
    }
    body = json.dumps({
        "operationName": "searchJobCardsByLocation",
        "variables": {"searchJobRequest": req},
        "query": QUERY,
    }).encode()
    r = urllib.request.Request(API, body, {
        "Content-Type": "application/json",
        "Authorization": "Bearer Status|unauthenticated|Session|",
        "Country": "United Kingdom",
        "iscanary": "false",
        "Origin": "https://www.jobsatamazon.co.uk",
        "Referer": "https://www.jobsatamazon.co.uk/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    })
    data = json.loads(urllib.request.urlopen(r, timeout=30).read().decode())
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]["searchJobCardsByLocation"]["jobCards"] or []


def is_part_time(job):
    text = f"{job.get('jobType')} {job.get('employmentType')} {job.get('jobTitle')}".lower()
    return any(k in text for k in ("part", "flex", "reduced"))


def notify(title, message, click=None, priority="urgent"):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        print("NTFY_TOPIC not set; would send:", title, "|", message)
        return
    headers = {"Title": title.encode("ascii", "ignore").decode(), "Priority": priority,
               "Tags": "rotating_light,briefcase"}
    if click:
        headers["Click"] = click
        headers["Actions"] = f"view, Apply now, {click}"
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", message.encode(), headers)
    urllib.request.urlopen(req, timeout=30)


def main():
    if os.environ.get("TEST_ALERT") == "1":
        notify("Test: Amazon job alert", "Bot set up ho gaya! Ye test alarm hai.")
        return

    only_pt = os.environ.get("ONLY_PART_TIME", "1") == "1"
    jobs = fetch_jobs()
    print(f"Found {len(jobs)} jobs within {RADIUS_MILES} miles of Bolton")
    for j in jobs:
        print(f"  - {j['jobTitle']} | {j.get('jobType')} | {j.get('locationName') or j.get('city')} "
              f"| {j.get('distance')} mi | pt={is_part_time(j)}")

    first_run = not SEEN_FILE.exists()
    seen = set(json.loads(SEEN_FILE.read_text())) if not first_run else set()

    new = [j for j in jobs if j["jobId"] not in seen and (is_part_time(j) or not only_pt)]
    for j in new:
        pay = ""
        if j.get("totalPayRateMax"):
            pay = f"£{j.get('totalPayRateMin')}-{j.get('totalPayRateMax')}/hr"
        where = j.get("locationName") or j.get("city") or ""
        dist = j.get("distance")
        msg = f"{j['jobTitle']}\n{where} ({dist} mi)\n{j.get('jobType') or ''} {pay}".strip()
        print("NEW:", msg.replace("\n", " | "))
        notify("NEW Amazon job!", msg, APPLY_URL.format(j["jobId"]))

    seen |= {j["jobId"] for j in jobs}
    SEEN_FILE.write_text(json.dumps(sorted(seen)))
    print(f"{len(new)} new matching job(s) alerted")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # report but don't spam
        print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
