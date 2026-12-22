#!/bin/bash

# Check if the script is being sourced
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    echo "Error: This script must be sourced, not executed, to set the environment for your current shell."
    echo "Usage: source env.sh"
    exit 1
fi

# Function to load secret from file
load_secret() {
    local file=$1
    local var_name=$2
    if [[ -f "$file" ]]; then
        export "$var_name"=$(cat "$file")
    else
        echo "Warning: $file not found. $var_name not set."
    fi
}

# google oauth setup
load_secret "private/oauth-client-id.txt" "GOOGLE_CLIENT_ID"
load_secret "private/oauth-client-secret.txt" "GOOGLE_CLIENT_SECRET"
load_secret "private/flask-secret-key.txt" "FLASK_SECRET_KEY"

# google books api setup
load_secret "private/books-api-key.txt" "GOOGLE_BOOKS_API_KEY"
