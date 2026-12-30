# Backups of the bookings

## Every night at 2:00
1. Copy all bookings: `pg_dump -h bookings-db -d tideline -Fd -f /backups/today`
   The address is the one that the booking API uses. Ravi’s Codex keeps it.
2. Rename the folder to the date.
3. Delete copies that are older than 30 days.

## Get a night back
1. Tell the desk that nobody can book for ten minutes.
2. A person must agree first. Then empty the database and load the copy: `pg_restore --clean --if-exists -h bookings-db -d tideline /backups/DATE`
3. Compare the number of bookings in Postgres with the nightly report.
4. Tell the desk that they can book again.

## If something fails
Call Meera. The copies stay in Frankfurt, like all our servers.
