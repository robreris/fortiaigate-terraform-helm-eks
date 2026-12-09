{{- define "fortiaigate.checkDatabaseProfile" -}}
{{- $context := .context -}}
{{- $namespace := include "common.names.namespace" $context -}}
{{- if $context.Release.IsUpgrade -}}
  {{- $live := lookup "apps/v1" "StatefulSet" $namespace .name -}}
  {{- if $live -}}
    {{- $annotations := $live.metadata.annotations | default dict -}}
    {{- $current := get $annotations "fortiaigate.com/database-profile" | default "legacy" -}}
    {{- if ne $current .profile -}}
      {{- fail (printf "Database image profile change for %s requires a fresh installation on new volumes" .name) -}}
    {{- end -}}
  {{- end -}}
{{- else if eq .profile "fortinet" -}}
  {{- $claim := printf "%s-%s-0" .volume .name -}}
  {{- if lookup "v1" "PersistentVolumeClaim" $namespace $claim -}}
    {{- fail (printf "Fresh installation requires a new data volume. Claim %s already exists" $claim) -}}
  {{- end -}}
{{- end -}}
{{- end -}}
