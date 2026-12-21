#!/bin/zsh

# google oauth setup
export GOOGLE_CLIENT_ID=`cat private/oauth-client-id.txt`
export GOOGLE_CLIENT_SECRET=`cat private/oauth-client-secret.txt`
export FLASK_SECRET_KEY=`cat private/flash-secret-key.txt`

# google books api setup
export GOOGLE_BOOKS_API_KEY=`cat private/api-key.txt`
