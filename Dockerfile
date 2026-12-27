FROM nginx:alpine

# Copy the static HTML files to Nginx's hosting directory
COPY index.html /usr/share/nginx/html/
COPY images/ /usr/share/nginx/html/images/
#COPY tabs/ /usr/share/nginx/html/tabs/
# Override the default Nginx config to use port 8080
COPY default.conf /etc/nginx/conf.d/default.conf

EXPOSE 8080
