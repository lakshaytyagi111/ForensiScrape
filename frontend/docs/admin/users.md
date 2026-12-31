# Users

For administrators, under **Administration**. Every change here is written to the **Log** with your name.

## Add a user

1. Open **Administration**, **Users**, and enter a name and a role.
2. The first time, the app asks who runs this installation and how to reach them. Your users must be able to see this. **Anyone who can
   open the login page can read it.**
3. Copy the setup link. It is **shown only once**. Send it only to this person, in a way you trust: whoever opens it first can choose the password.

The person opens the link, chooses a password, and logs in with the name you entered. The link works once, for 72 hours.
An e-mail address is never needed. The app sends no e-mail.

If you open the app at `localhost`, the link works only on your own computer. For people at other computers, open the app at the
address they use, and make the link there.

## What you can do with an account

| Button | What happens |
|---|---|
| Make admin, Remove admin role | Works at once. Administrators manage users, settings, the crawler and the agents |
| Deactivate | All sessions end, login is refused, an unused link stops working. Pages, chats and cases stay |
| Activate | Login works again. An account without a password needs a new link |
| New setup link | For a forgotten password. **The old password and all sessions end at once**, not when the link is used |
| End sessions | Logs the person out everywhere, for example after a lost laptop. The password stays |

The list shows who has not chosen a password yet, and whether their link has expired. An account cannot be deleted yet.

You cannot change your own account in this list, so that one administrator always remains. Your name and password are in your **Profile**.

`LEA` is a role of older versions. Such accounts keep it, but it cannot be given any more.

## Let people register themselves

Under **Administration**, **Settings**, you can open registration. Then **everyone who can open the site** can create an account and
use it. Do this only where strangers cannot reach the site.

## No administrator can log in

Someone with access to the server makes a new link in the backend folder. The old password works until the link is used:

```powershell
.venv\Scripts\python -m app.make_admin --link NAME
```
