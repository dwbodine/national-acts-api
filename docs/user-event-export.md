# Combined user event export

`GET /events/export/user-summary` returns one CSV containing event summaries for
the signed-in user's sellers that grant Export Data permission. Send the usual
Bearer access token in the `Authorization` header.

The CSV includes Seller Name, Date, Title, Venue, Location, Tickets sold, and
combined summary totals. It uses the existing event-summary format, including
cancelled events and ignoring visibility flags, while excluding external events.

Query parameters:

| Parameter | Behavior |
| --- | --- |
| `email` | Admin-only user selection. Without it, exports the signed-in user's sellers. |
| `showRevenueData` | Set to `1` to include revenue when the selected user has View Revenue Data permission for every included seller. |
| `showServiceFees` | Set to `1` to include service fees when the selected user has View Service Fees permission for every included seller. Extended fee columns are included automatically when that user also has View Extended Fees permission (16) for every included seller. |

For example, sign in as `dwbodine@hotmail.com` and request:

```text
/events/export/user-summary
```

An administrator can select this user with:

```text
/events/export/user-summary?email=dwbodine%40hotmail.com
```

In the local test database this user is linked to Armored Saint (18), Cradle of
Filth (23), and Glenn Hughes (40). Memberships and export permissions are loaded
from the database for each request; these IDs are examples.
Armored Saint lacks Export Data permission for this user and is excluded. The
local account check returned 326 event rows across Cradle of Filth and Glenn Hughes.

The download filename is `user-event-summary.csv`. An account with no exportable sellers returns 403 without querying events.
An unknown selected user returns 404. A permitted selection with no events
returns an empty CSV, matching the existing summary export.
