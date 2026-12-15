# Nginx server blokk - a Kubernetes ConfigMapból kerül a /etc/nginx/conf.d/default.conf helyére.
#
# Szándékosan NINCS upstream keepalive: így minden kérés új TCP kapcsolat a Service felé,
# és a kube-proxy különböző backend Podokra terelheti őket (/api/info -> eltérő hostname-ek).

server {
    listen 80;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    # Kezdőoldal
    location = / {
        try_files /index.html =404;
    }

    # API kérések -> Python backend (Kubernetes Service DNS név, nem Pod IP)
    location /api/ {
        proxy_pass http://python-backend:8591;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 5s;
        proxy_read_timeout    60s;   # a /api/compute akár 15 mp-ig is tarthat
    }

    # Health check -> Python backend
    location = /health {
        proxy_pass http://python-backend:8591;
        proxy_set_header Host $host;
        proxy_connect_timeout 5s;
        proxy_read_timeout    10s;
    }
}
