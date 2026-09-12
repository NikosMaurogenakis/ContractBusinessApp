# ---- Stage 1: build CSS with Tailwind ----
FROM node:18-alpine AS build

WORKDIR /app

# Install Tailwind CLI (pinned to v3 for a stable, predictable CLI binary)
RUN npm init -y && npm install -D tailwindcss@3

# Config + source CSS
COPY tailwind.config.js input.css ./

# HTML files live in public/ — tailwind.config.js content globs scan this folder
COPY public/ ./public/

# Build the CSS
RUN npx tailwindcss -i ./input.css -o ./public/output.css --minify

RUN HASH=$(md5sum ./public/output.css | cut -c1-8) && \
    find ./public -name '*.html' -exec sed -i "s/output\.css/output.css?v=${HASH}/g" {} +

# ---- Stage 2: Nginx (unchanged from your original setup) ----
FROM nginx:alpine

# We copy our own settings file
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copy our HTML files (now including the compiled + hashed output.css) to the Nginx folder
COPY --from=build /app/public/ /usr/share/nginx/html/

# We are removing door 80 from the container
EXPOSE 80

# Let's start the server
CMD ["nginx", "-g", "daemon off;"]