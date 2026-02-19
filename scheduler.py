import schedule
import time
from main import main

schedule.every().day.at("08:00").do(main)
schedule.every().day.at("18:00").do(main)

print("Scheduler started. Runs at 08:00 and 18:00 daily.")
main()  # Run immediately on startup

while True:
    schedule.run_pending()
    time.sleep(60)
