"""One-time Garmin Connect login for geoid_to_garmin.py. Run it yourself in a terminal:

    ~/.venvs/garmin/bin/python ~/Developer/israman-app/sync/garmin_login.py

It asks for your Garmin email, password and (if on) the MFA code, and saves only the login tokens to
~/.config/intervals/garminconnect (readable by you only). The password is not stored.
"""
import getpass, os
from garminconnect import Garmin

TOKENS = os.path.expanduser('~/.config/intervals/garminconnect')
os.makedirs(TOKENS, mode=0o700, exist_ok=True)
os.chmod(TOKENS, 0o700)
email = input('Garmin email: ').strip()
pw = getpass.getpass('Garmin password (not shown): ')
g = Garmin(email, pw, prompt_mfa=lambda: input('MFA code: ').strip())
g.login(TOKENS)
for f in os.listdir(TOKENS):
    os.chmod(os.path.join(TOKENS, f), 0o600)
print('OK, logged in as', g.get_full_name(), '- tokens saved in', TOKENS)
