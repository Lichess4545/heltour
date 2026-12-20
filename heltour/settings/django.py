import os

import django_stubs_ext

from .environment import BASE_DIR, DEBUG, HELTOUR_APP, STATIC_ROOT

django_stubs_ext.monkeypatch()

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

ADMINS = []

SITE_ID = 1

INSTALLED_APPS = [
    "cacheops",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "heltour.%s" % HELTOUR_APP,
    "reversion",
    "bootstrap3",
    "django_ckeditor_5",
    "django_comments",
    "heltour.comments",
    "impersonate",
    "sass_processor",
    "django_celery_beat",
    "django_celery_results",
    "rest_framework",
    "heltour.api_v2",
]

if DEBUG:
    INSTALLED_APPS.append("debug_toolbar")

COMMENTS_APP = "heltour.comments"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "heltour.api_v2.authentication.ApiKeyAuthentication"
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "impersonate.middleware.ImpersonateMiddleware",
    "heltour.tournament.middlewares.RejectNullMiddleware",
]

if DEBUG:
    MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")

ROOT_URLCONF = "heltour.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "heltour.tournament.context_processors.common_settings",
            ],
        },
    },
]

WSGI_APPLICATION = "heltour.wsgi.application"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "heltour.tournament.auth.LeagueAuthBackend",
]

IMPERSONATE_REDIRECT_URL = "/"

LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = "/"
SESSION_COOKIE_AGE = 4838400

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
MEDIA_URL = "/media/"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "heltour.storage.VersionedStaticFilesStorage"},
}

STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
    "sass_processor.finders.CssFinder",
]

SASS_PROCESSOR_ROOT = STATIC_ROOT
SASS_PROCESSOR_INCLUDE_DIRS = [
    os.path.join(BASE_DIR, "heltour/tournament/static/tournament/css"),
]
SASS_PROCESSOR_AUTO_INCLUDE = False
SASS_PRECISION = 8
SASS_OUTPUT_STYLE = "nested" if DEBUG else "compressed"

DATA_UPLOAD_MAX_MEMORY_SIZE = 26214400

BOOTSTRAP3 = {
    "set_placeholder": False,
}

customColorPalette = [
    {
        "color": "hsl(4, 90%, 58%)",
        "label": "Red"
    },
    {
        "color": "hsl(340, 82%, 52%)",
        "label": "Pink"
    },
    {
        "color": "hsl(291, 64%, 42%)",
        "label": "Purple"
    },
    {
        "color": "hsl(262, 52%, 47%)",
        "label": "Deep Purple"
    },
    {
        "color": "hsl(231, 48%, 48%)",
        "label": "Indigo"
    },
    {
        "color": "hsl(207, 90%, 54%)",
        "label": "Blue"
    },
]

CKEDITOR_5_CONFIGS = {
    "default": {
        "licenseKey": "GPL",
        "blockToolbar": [
            "paragraph", "heading1", "heading2", "heading3",
            "|",
            "bulletedList", "numberedList",
            "|",
            "blockQuote",
        ],
        "toolbar": {
            "items": [
                "undo", "redo", "|",
                "heading", "|",
                "removeFormat", "|",
                "indent", "outdent", "|",
                "bold", "italic", "link", "underline", "strikethrough", "code",
                "subscript", "superscript", "highlight", "|",
                "codeBlock", "sourceEditing", "insertImage",
                "bulletedList", "numberedList", "todoList", "-",
                "blockQuote", "|",
                "fontSize", "fontFamily", "fontColor", "fontBackgroundColor", "|",
                "insertTable", "mediaEmbed",
            ],
            "shouldNotGroupWhenFull": "true"
        },
        "image": {
            "toolbar": [
                "imageTextAlternative", "|", "imageStyle:alignLeft",
                "imageStyle:alignRight", "imageStyle:alignCenter", "imageStyle:side",
                "|"
            ],
            "styles": [
                "full",
                "side",
                "alignLeft",
                "alignRight",
                "alignCenter",
            ]

        },
        "table": {
            "contentToolbar": ["tableColumn", "tableRow", "mergeTableCells",
            "tableProperties", "tableCellProperties"],
            "tableProperties": {
                "borderColors": customColorPalette,
                "backgroundColors": customColorPalette
            },
            "tableCellProperties": {
                "borderColors": customColorPalette,
                "backgroundColors": customColorPalette
            }
        },
        "heading": {
            "options": [
                {
                    "model": "paragraph",
                    "title": "Paragraph",
                    "class": "ck-heading_paragraph"
                },
                {
                    "model": "heading1",
                    "view": "h1",
                    "title": "Heading 1",
                    "class": "ck-heading_heading1"
                },
                {
                    "model": "heading2",
                    "view": "h2",
                    "title": "Heading 2",
                    "class": "ck-heading_heading2"
                },
                {
                    "model": "heading3",
                    "view": "h3",
                    "title": "Heading 3",
                    "class": "ck-heading_heading3"
                },
            ]
        },
    },
    "list": {
        "properties": {
            "styles": "true",
            "startIndex": "true",
            "reversed": "true",
        }
    },
}
CKEDITOR_5_FILE_UPLOAD_PERMISSION = "staff"

DEBUG_TOOLBAR_PATCH_SETTINGS = False
INTERNAL_IPS = ["127.0.0.1", "::1"]
if DEBUG:
    DEBUG_TOOLBAR_CONFIG = {
        "SHOW_TOOLBAR_CALLBACK": lambda request: True,
    }
