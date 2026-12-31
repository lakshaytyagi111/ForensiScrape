# First steps after installing

## 1. Open your setup link

The first administrator can only be made on the server itself, so no stranger can be faster than you.

**On Windows**, `start.cmd` does it: it shows a setup link for the account `admin` in its window and opens it in your browser.

**On Linux or by hand**, run this in the backend folder while the app is running, and open the address after `SETUP_LINK=`:

```bash
.venv/bin/python -m app.make_admin --if-empty
```

The link works once, for 72 hours. Whoever has it can become administrator, so do not save or send it. If you lost it, start the
app again or repeat the command. If no link appears, somebody can log in already.

## 2. Choose your password

Choose a password of at least 8 characters, and log in as `admin`.
**Crawler**, **Agents** and **Administration** are in the menu. In a narrow window, the button at the top left opens the menu.

Keep the password safe. If you forget it, another administrator can make you a new link, or you make one on the server, in the
backend folder:

```powershell
.venv\Scripts\python -m app.make_admin --link admin
```

On Linux it is `.venv/bin/python -m app.make_admin --link admin`.

## 3. Load the abuse list

Open **Crawler** and press **Load the list from Ahmia**. It holds hashes of onion sites known for abuse material, which are then
never opened. **Until you load it, nothing is blocked**, so do this before your first scrape. Load it again now and then to update it.

## 4. Create an API key

Open **API Keys** and press **Create API Key**. Every scrape needs one. A key works for 30 days.

## 5. Save your first page

Open **Start Scrap**, enter an address and press **Start**. Your key is already chosen. A harmless first test is the Tor Project's own onion site:

```
http://2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion/
```

Onion sites often take 5 to 30 seconds. The result is also kept under **My Scraps**.

## 6. Optional: switch on the chat

Install Ollama and the model first ([step 4 of the installation](install-windows.md)). Then open **Agents**, check that a model is
selected, and press **Start**. Now open **Investigation chat** and ask: *What have I saved so far?*

## Add other people

Registration is closed at first. Open **Administration**, enter a name under **Add a user**, and give the person the link that
appears. [Users](../admin/users.md) explains the rest.

## Where to go next

- [Scraping pages](../using/scraping.md)
- [The investigation chat](../using/chat.md)
- [The crawler](../admin/crawler.md)
