# Profitell Trading Connect

See your own Interactive Brokers account inside [members.profitell.com](https://members.profitell.com/).

This small program runs on **your** computer. It reads your account from IBKR's own gateway and sends a
summary to your Members account, where only you can see it.

**It is read only.** It contains no code to place, change or cancel an order. The complete list of
addresses it may call is at the top of [`profitell_connect/gateway.py`](profitell_connect/gateway.py).

## What you need

- A Profitell Members account.
- An Interactive Brokers account (try it with your paper account first).
- [Java](https://adoptium.net) and [Python 3](https://www.python.org/downloads/) (3.9 or newer).
- IBKR's [Client Portal Gateway](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication)
  (`clientportal.gw.zip`), left in your Downloads folder. It is IBKR's software and is not included here.

## Set up

1. Download this project (green **Code** button, then **Download ZIP**) and unzip it.
2. Start it:
   - **Mac:** double-click `start-mac.command`. The first time, macOS blocks it: open
     System Settings, Privacy & Security, and press **Open Anyway**.
   - **Windows:** double-click `start-windows.bat`. If Windows warns you, choose **More info**, then **Run anyway**.
3. Sign in to IBKR on the page that opens (`https://localhost:5001`). Your browser warns that the
   certificate is not trusted: this is IBKR's own gateway on your computer.
4. In Members, open **Connect Interactive Brokers**, press **Get code**, and type the code into the program's window.

Leave the window open. Your account updates about once a minute.

## Run with Docker (Mac, Windows, Linux — no local Java/Python install needed)

1. Put IBKR's `clientportal.gw.zip` inside a `downloads/` folder next to `docker-compose.yml`.
2. Start the connector interactively to enter your pairing code:
   ```bash
   docker compose run --rm --service-ports connector
   ```
   *(Or pass `PROFITELL_PAIR_CODE=XXXXX-XXXXX docker compose up -d` for background mode.)*
3. Open `https://localhost:5001` in your browser on this computer and sign in to IBKR.
   `docker-compose.yml` binds `127.0.0.1:5001` only, so the gateway is never exposed to your network.

## What leaves your computer

- Account value, cash, buying power and profit/loss totals.
- Open positions and fills from the last seven days.
- The **last four characters** of your account number.

Your IBKR user name and password never leave IBKR's page on your computer.

## Good to know

- Updates arrive only while your computer is on and you are signed in. IBKR asks you to sign in again about once a day.
- IBKR allows one session per user name, so signing in here can sign you out of your IBKR trading app.
  A second IBKR user name avoids that.
- A gateway that this program installs accepts connections from your own computer only. If you already
  run your own gateway on port 5001, the program uses it as it is.
- To stop: close the window. To unlink: press **Disconnect** in Members, which also deletes the stored data.
  `python3 -m profitell_connect --unlink` deletes the key on your computer.
- The key and the gateway are kept in the `.profitell-connect` folder in your home folder.

## Not affiliated with Interactive Brokers

This project is not made, endorsed or supported by Interactive Brokers. You are responsible for
following IBKR's terms for your account. Nothing here is investment advice.

## For developers

```
python3 -m unittest discover -s tests
```

To point the program at a test server on your own computer: `PROFITELL_SERVER=http://127.0.0.1:5071`.
