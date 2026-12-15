# Nginx server blokk. A ConfigMap-et a Helm tpl függvénye rendereli,
# így a backend Service portja a values.yaml-ból jön.
#
# Szándékosan NINCS upstream keepalive: minden kérés új TCP kapcsolat a Service felé,
# így a kube-proxy különböző backend Podokra terelheti a kéréseket.

server {
    listen 80;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    location = / {
        try_files /index.html =404;
    }

    location /api/ {
        proxy_pass http://python-backend:{{ .Values.python.service.port }};
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 5s;
        proxy_read_timeout    60s;
    }

    location = /health {
        proxy_pass http://python-backend:{{ .Values.python.service.port }};
        proxy_set_header Host $host;
        proxy_connect_timeout 5s;
        proxy_read_timeout    10s;
    }
}
