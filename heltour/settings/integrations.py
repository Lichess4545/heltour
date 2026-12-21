from .environment import LICHESS_DOMAIN

EMAIL_BACKEND = "heltour.tournament.email_backend.CountingEmailBackend"

LICHESS_OAUTH_ACCOUNT_URL = f"{LICHESS_DOMAIN}api/account"
LICHESS_OAUTH_EMAIL_URL = f"{LICHESS_DOMAIN}api/account/email"
LICHESS_OAUTH_AUTHORIZE_URL = f"{LICHESS_DOMAIN}oauth"
LICHESS_OAUTH_TOKEN_URL = f"{LICHESS_DOMAIN}api/token"
