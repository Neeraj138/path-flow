{{- define "pathflow.name" -}}
{{ printf "%s-pathflow" .Release.Name | trunc 49 | trimSuffix "-" }}
{{- end -}}

{{- define "pathflow.connections" -}}
- name: DATABASE_URL
  valueFrom:
    secretKeyRef:
      name: {{ .Values.connections.secretName }}
      key: {{ .Values.connections.postgresKey }}
- name: REDIS_URL
  valueFrom:
    secretKeyRef:
      name: {{ .Values.connections.secretName }}
      key: {{ .Values.connections.redisKey }}
{{- end -}}
