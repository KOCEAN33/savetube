{{- define "savetube.fullname" -}}
{{- if contains .Chart.Name .Release.Name -}}
{{- .Release.Name | trunc 50 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 50 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "savetube.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "savetube.labels" -}}
{{ include "savetube.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "savetube.image" -}}
{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}
{{- end -}}

{{- define "savetube.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: [ALL]
{{- end -}}

{{- define "savetube.potProviderImage" -}}
{{ .Values.potProvider.image.repository }}:{{ .Values.potProvider.image.tag }}
{{- end -}}

{{/* Native sidecar. No auth, so it binds loopback and only its own pod reaches it. */}}
{{- define "savetube.potProvider" -}}
- name: pot-provider
  image: {{ include "savetube.potProviderImage" . }}
  restartPolicy: Always
  args: ["--host", "127.0.0.1"]
  securityContext:
    allowPrivilegeEscalation: false
    capabilities:
      drop: [ALL]
  resources:
    {{- toYaml .Values.potProvider.resources | nindent 4 }}
{{- end -}}

{{/* The database Secret of one process, a key under database. Takes a dict
of the root context as "root" and the process as "process". */}}
{{- define "savetube.databaseSecret" -}}
{{- $db := .root.Values.database -}}
{{- (get $db .process).existingSecret | default $db.existingSecret -}}
{{- end -}}

{{/* Env every savetube container carries. Takes the same dict as
savetube.databaseSecret. */}}
{{- define "savetube.dbEnv" -}}
{{- $db := .root.Values.database -}}
- name: SAVETUBE_LOG_LEVEL
  value: {{ .root.Values.logLevel | quote }}
- name: SAVETUBE_DATABASE_URL
  valueFrom:
    secretKeyRef:
      name: {{ include "savetube.databaseSecret" . }}
      key: {{ (get $db .process).key | default $db.key }}
{{- end -}}

{{/* The cookie profiles, when cookies.existingSecret is set: every key
`<name>.txt` of the Secret is the profile `<name>`. Only the pods that run
yt-dlp mount them. The internet-facing web pod never does. */}}
{{- define "savetube.cookiesEnv" -}}
- name: SAVETUBE_COOKIES_DIR
  value: /secrets/cookies
{{- end -}}

{{- define "savetube.cookiesMount" -}}
- name: cookies
  mountPath: /secrets/cookies
  readOnly: true
{{- end -}}

{{- define "savetube.cookiesVolume" -}}
- name: cookies
  secret:
    secretName: {{ .Values.cookies.existingSecret }}
{{- end -}}

{{- define "savetube.archiveRootEnv" -}}
- name: SAVETUBE_ARCHIVE_ROOT
  value: /archive
{{- end -}}

{{- define "savetube.archiveVolume" -}}
- name: archive
  persistentVolumeClaim:
    claimName: {{ required "archive.existingClaim is required" .Values.archive.existingClaim }}
{{- end -}}

{{/* The archive for the web pod, which only reads stored files for playback.
Both the claim and the mount are read-only, so the pod cannot write the tree. */}}
{{- define "savetube.archiveReadOnlyMount" -}}
- name: archive
  mountPath: /archive
  readOnly: true
{{- end -}}

{{- define "savetube.archiveReadOnlyVolume" -}}
{{ include "savetube.archiveVolume" . }}
    readOnly: true
{{- end -}}

{{/* Env for a container that downloads or reads the archive tree. */}}
{{- define "savetube.archiveEnv" -}}
{{ include "savetube.archiveRootEnv" . }}
{{- if .Values.cookies.existingSecret }}
{{ include "savetube.cookiesEnv" . }}
{{- end }}
{{- end -}}

{{- define "savetube.archiveMounts" -}}
- name: archive
  mountPath: /archive
- name: tmp
  mountPath: /tmp
{{- if .Values.cookies.existingSecret }}
{{ include "savetube.cookiesMount" . }}
{{- end }}
{{- end -}}

{{- define "savetube.archiveVolumes" -}}
{{ include "savetube.archiveVolume" . }}
- name: tmp
  emptyDir: {}
{{- if .Values.cookies.existingSecret }}
{{ include "savetube.cookiesVolume" . }}
{{- end }}
{{- end -}}

{{/* The staging volume of the worker and the scheduler (staging.existingClaim).
Each include renders nothing without a claim. */}}
{{- define "savetube.stagingEnv" -}}
{{- if .Values.staging.existingClaim -}}
- name: SAVETUBE_STAGING_ROOT
  value: /staging
{{- end }}
{{- end -}}

{{- define "savetube.stagingMount" -}}
{{- if .Values.staging.existingClaim -}}
- name: staging
  mountPath: /staging
{{- end }}
{{- end -}}

{{- define "savetube.stagingVolume" -}}
{{- if .Values.staging.existingClaim -}}
- name: staging
  persistentVolumeClaim:
    claimName: {{ .Values.staging.existingClaim }}
{{- end }}
{{- end -}}

{{/* A new volume's root belongs to root. A pod-level fsGroup would also
recursively chown the archive, a local PV, so one root container owns the
staging root alone. */}}
{{- define "savetube.stagingOwner" -}}
{{- if .Values.staging.existingClaim -}}
- name: staging-owner
  image: {{ include "savetube.image" . }}
  imagePullPolicy: {{ .Values.image.pullPolicy }}
  command: ["chown", "{{ .Values.podSecurityContext.runAsUser }}:{{ .Values.podSecurityContext.runAsGroup }}", "/staging"]
  securityContext:
    runAsUser: 0
    runAsNonRoot: false
    allowPrivilegeEscalation: false
    readOnlyRootFilesystem: true
    capabilities:
      drop: [ALL]
      add: [CHOWN]
  volumeMounts:
    {{- include "savetube.stagingMount" . | nindent 4 }}
{{- end }}
{{- end -}}

{{- define "savetube.podCommon" -}}
securityContext:
  {{- toYaml .Values.podSecurityContext | nindent 2 }}
{{- with .Values.imagePullSecrets }}
imagePullSecrets:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

{{/* GET /healthz on the process's asyncio loop: a stuck loop fails it. */}}
{{- define "savetube.livenessProbe" -}}
livenessProbe:
  httpGet:
    path: /healthz
    port: health
  initialDelaySeconds: 10
  periodSeconds: 10
  failureThreshold: 3
{{- end }}
