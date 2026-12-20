from django.conf import settings
from django.contrib import admin
from django.urls import path, re_path, include
from remote_app import sign_in
from remote_app.views import logout_view

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/logout/', logout_view, name='logout'),
    # Django's auth URLs stay ahead of allauth's, so the local username and
    # password form remains the page at accounts/login/. allauth serves only
    # what falls through, which is the GitHub flow under accounts/github/.
    path('accounts/', include('django.contrib.auth.urls')),
    path('accounts/', include('allauth.urls')),
    path('', include('remote_app.urls')),
]

if settings.SIGN_IN_MOUNT:
    # Ahead of the login and GitHub pages above, whose URL names still resolve.
    urlpatterns = [
        path(settings.LOGIN_URL.lstrip('/'), sign_in.hand_over, name='sign_in_hand_over'),
        re_path(r'^accounts/(?:login|signup|github|3rdparty|social)/', sign_in.to_hand_over),
    ] + urlpatterns
