# Users

For administrators, under **Users** in the menu. Every change here is written to the **Log** with your name.

## Add a user

1. Open **Users** and enter a name and a role.
2. The first time, the app asks who runs this installation and how to reach them. Your users must be able to see this. **Anyone who can
   open the login page can read it.**
3. Copy the setup link. It is **shown only once**. Send it only to this person, in a way you trust: whoever opens it first can choose the password.

The person opens the link, chooses a password, and logs in with the name you entered. The link works once, for 72 hours.
An e-mail address is never needed. The app sends no e-mail.

If you open the app at `localhost`, the link works only on your own computer. The installation with `start.cmd` can be reached from no other
computer, so for a team, [install it on a server](../getting-started/install-docker.md). If the app has an address for other computers, open it there
and make the link there.

## What you can do with an account

| Button | What happens |
|---|---|
| Make admin, Remove admin role | Works at once. Administrators manage users, settings, the crawler and the agents |
| Deactivate | All sessions end, login is refused, an unused link stops working. Pages, chats and cases stay |
| Activate | Login works again. An account without a password needs a new link |
| New setup link | For a forgotten password. **The old password and all sessions end at once**, not when the link is used |
| End sessions | Logs the person out everywhere, for example after a lost laptop. The password stays |
| Delete | Deletes the account for good, see below |
| Limits | How much this person may scrape and ask, see below |

The list shows who has not chosen a password yet, and whether their link has expired.

Of your own account you can change only the limits in this list, so that one administrator always remains. Your name and password are in **Your account**, which opens with your name in the menu.

`LEA` is a role of older versions. Such accounts keep it, but it cannot be given any more.

## Delete a user

**This cannot be undone or stopped.** If the person may come back, or you only want to keep them out, press **Deactivate** instead.

1. Press **Delete** beside the name. The app says how many cases, chats and saved pages the user has. Nothing is deleted yet.
2. Type the username and press **Delete for good**.

| | |
|---|---|
| At once | The person is logged out everywhere and cannot log in. Their chats, cases, watches, open requests, waiting scrapes, own limits and setup links are deleted |
| In the background | Their saved pages stay for the others, under the name `(deleted)`. Pages and sites of the crawler go to an administrator. Then the user disappears from the list |
| What stays | The username in the admin log, their entries in the request log, and everything in your backups. You can let the [request log](settings.md) be deleted after some time |

**A user who owns a [case on hold](hidden-pages.md) cannot be deleted.** Lift the hold first, or deactivate the user.

## Limits for one user

[Settings](settings.md) hold the limits for everybody. Press **Limits** beside a name to set something else for this person:

| Choice | Meaning |
|---|---|
| Default | What the settings say, also when they change later |
| A number | Exactly this many |
| Unlimited | No limit. Scrapes at the same time still stop at the ceiling of the server |
| None allowed | The person cannot start scrapes, or cannot ask questions. Reading saved pages still works |

- It works at once. A lower limit stops nothing that already waits or runs.
- For scrapes, **None allowed** in one of the three fields is enough to refuse all new ones.
- **Administrators have limits too**, but can change their own here.
- The form shows what the person has used. Every change is written to the **Log**.

## Let people register themselves

Under **Settings** you can open registration. Then **everyone who can open the site** can create an account and
use it. Do this only where strangers cannot reach the site.

## No administrator can log in

Someone with access to the server makes a new link in the backend folder. The old password works until the link is used:

```powershell
.venv\Scripts\python -m app.make_admin --link NAME
```
