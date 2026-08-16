# We use the lightest version of Nginx
FROM nginx:alpine

# We copy our own settings file
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copy our HTML files to the Nginx folder
COPY public/ /usr/share/nginx/html/

# We are removing door 80 from the container
EXPOSE 80

# Let's start the server
CMD ["nginx", "-g", "daemon off;"]