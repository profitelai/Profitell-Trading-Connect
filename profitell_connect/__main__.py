"""Run with:  python3 -m profitell_connect

  --once     send one update and stop
  --unlink   forget the key saved on this computer
"""
import argparse
import os
import sys
import time
import webbrowser

from . import gateway, members, setup_gateway, snapshot

EVERY_SECONDS = 60
SIGN_IN_PAGE = "https://localhost:%d" % setup_gateway.PORT


def say(text):
    print(time.strftime("%H:%M:%S"), text, flush=True)


def ensure_link(server):
    link = members.load()
    if link and link["server"] == server:
        return link
    env_code = os.environ.get("PROFITELL_PAIR_CODE", "").strip()
    if env_code:
        members.pair(server, env_code)
        say("This computer is now linked to your Members account.")
        return members.load()
    print("\nIn Members, open Connect Interactive Brokers and press 'Get code'.")
    print("Members: %s/connect\n" % server)
    while True:
        try:
            members.pair(server, input("Type the code here: "))
            say("This computer is now linked to your Members account.")
            return members.load()
        except members.Refused as error:
            print(error)
        except OSError as error:
            print("Could not reach Members:", error)


def main():
    parser = argparse.ArgumentParser(prog="profitell_connect")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--unlink", action="store_true")
    args = parser.parse_args()
    if args.unlink:
        members.forget()
        print("The key on this computer is deleted.")
        return 0
    server = members.check_url(os.environ.get("PROFITELL_SERVER", members.DEFAULT_URL))
    print("ProfitEll Trading Connect (read only: it cannot place orders)")
    process = None
    try:
        process = setup_gateway.start()
        link = ensure_link(server)
        ibkr = gateway.Gateway()
        opened = False
        while True:
            wait = EVERY_SECONDS
            try:
                record = snapshot.build(ibkr)
                members.send(link, record)
                say("Sent %d positions and %d recent trades." % (len(record["positions"]), len(record["trades"])))
                opened = False
                if args.once:
                    return 0
                ibkr.call("POST", "/tickle")
            except gateway.NotSignedIn:
                say("Waiting for you to sign in to IBKR at " + SIGN_IN_PAGE)
                if not opened:
                    if not setup_gateway.IN_DOCKER:
                        webbrowser.open(SIGN_IN_PAGE)
                    opened = True
                wait = 10
            except gateway.GatewayError as error:
                say(str(error))
                wait = 10
            except members.Unpaired:
                say("Members no longer accepts this computer. Link it again.")
                members.forget()
                link = ensure_link(server)
                wait = 1
            except (members.Refused, OSError) as error:
                say("Could not send to Members: %s" % error)
            time.sleep(wait)
    except (FileNotFoundError, ValueError) as error:
        print(error)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
        return 0
    finally:
        if process:
            setup_gateway.stop(process)


if __name__ == "__main__":
    sys.exit(main())
