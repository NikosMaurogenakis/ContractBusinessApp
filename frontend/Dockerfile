# Χρησιμοποιούμε την πιο ελαφριά έκδοση του Nginx
FROM nginx:alpine

# Αντιγράφουμε το δικό μας αρχείο ρυθμίσεων
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Αντιγράφουμε τα HTML αρχεία μας στον φάκελο του Nginx
COPY public/ /usr/share/nginx/html/

# Εκθέτουμε την πόρτα 80 του container
EXPOSE 80

# Ξεκινάμε τον server
CMD ["nginx", "-g", "daemon off;"]