# Backups of the bookings

## Every night at 2:00
1. Copy all bookings: `mongodump --uri mongodb://bookings-db:27017/tideline --out /backups/today`
   The address is the one that the booking API uses. Ravi’s Codex keeps it.
2. Rename the folder to the date.
3. Delete copies that are older than 30 days.

## Get a night back
1. Tell the desk that nobody can book for ten minutes.
2. Empty the database and load the copy: `mongorestore --drop /backups/DATE`
3. Compare the number of bookings in MongoDB with the nightly report.
4. Tell the desk that they can book again.

## If something fails
Call Meera. The copies stay in Frankfurt, like all our servers.
