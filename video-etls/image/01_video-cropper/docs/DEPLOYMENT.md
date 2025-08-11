# Kubernetes Deployment Guide

This guide covers deploying the Video Cropper Service to Kubernetes environments.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Quick Start](#quick-start)
3. [Configuration Management](#configuration-management)
4. [Deployment Strategies](#deployment-strategies)
5. [Scaling Configuration](#scaling-configuration)
6. [Network Policies](#network-policies)
7. [Security Best Practices](#security-best-practices)
8. [Monitoring Setup](#monitoring-setup)
9. [Troubleshooting Deployment](#troubleshooting-deployment)

## Prerequisites

### Required Components

- Kubernetes cluster (1.19+)
- kubectl configured
- Helm 3 (optional, for Helm deployment)
- Container registry access
- RabbitMQ deployed in cluster
- S3 access credentials

### Namespace Setup

```bash
# Create namespace
kubectl create namespace video-processing

# Set as default namespace
kubectl config set-context --current --namespace=video-processing
```

## Quick Start

### 1. Build and Push Docker Image

```bash
# Build image
docker build -t video-cropper:latest -f docker/Dockerfile .

# Tag for registry
docker tag video-cropper:latest your-registry.com/video-cropper:latest

# Push to registry
docker push your-registry.com/video-cropper:latest
```

### 2. Create Secrets

```bash
# Create S3 credentials secret
kubectl create secret generic s3-credentials \
  --from-literal=AWS_ACCESS_KEY_ID=your-access-key \
  --from-literal=AWS_SECRET_ACCESS_KEY=your-secret-key \
  --from-literal=AWS_REGION=us-east-1 \
  --from-literal=S3_INPUT_BUCKET=oriane-contents \
  --from-literal=S3_OUTPUT_BUCKET=oriane-crops \
  -n video-processing

# Create RabbitMQ credentials secret
kubectl create secret generic rabbitmq-credentials \
  --from-literal=RABBITMQ_USERNAME=user \
  --from-literal=RABBITMQ_PASSWORD=password \
  -n video-processing
```

### 3. Apply ConfigMap

```yaml
# configmap.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: video-cropper-config
  namespace: video-processing
data:
  # S3 Configuration
  S3_REGION: "us-east-1"
  S3_INPUT_BUCKET: "oriane-contents"
  S3_OUTPUT_BUCKET: "oriane-crops"
  
  # RabbitMQ Configuration
  RABBITMQ_HOST: "rabbitmq.messaging.svc.cluster.local"
  RABBITMQ_PORT: "5672"
  RABBITMQ_QUEUE: "video-cropper"
  
  # Processing Configuration
  ORN_CROP_PROBES: "5"
  ORN_CROP_CLIP_SECS: "5"
  ORN_CROP_SAFE_MARGIN: "4"
  ORN_CROP_DETECT_ARGS: "24:16:0"
  ORN_CROP_ENCODER: "libx264"
  ORN_CROP_PRESET: "medium"
  ORN_CROP_TUNE: "film"
  ORN_CROP_CQ: "23"
  
  # Job Configuration
  JOB_MESSAGE_LIMIT: "100"
  
  # Health Check Configuration
  HEALTH_CHECK_PORT: "8080"
  
  # Logging
  LOG_LEVEL: "INFO"
```

```bash
kubectl apply -f configmap.yaml
```

### 4. Deploy as Kubernetes Job

```yaml
# job.yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: video-cropper-job
  namespace: video-processing
spec:
  parallelism: 3
  completions: 10
  backoffLimit: 3
  template:
    metadata:
      labels:
        app: video-cropper
        job-name: video-cropper-job
    spec:
      restartPolicy: OnFailure
      containers:
      - name: video-cropper
        image: your-registry.com/video-cropper:latest
        envFrom:
        - configMapRef:
            name: video-cropper-config
        - secretRef:
            name: s3-credentials
        - secretRef:
            name: rabbitmq-credentials
        resources:
          requests:
            memory: "1Gi"
            cpu: "500m"
          limits:
            memory: "2Gi"
            cpu: "2000m"
        volumeMounts:
        - name: temp
          mountPath: /tmp
        livenessProbe:
          httpGet:
            path: /health
            port: 8080
          initialDelaySeconds: 30
          periodSeconds: 30
        readinessProbe:
          httpGet:
            path: /ready
            port: 8080
          initialDelaySeconds: 20
          periodSeconds: 10
      volumes:
      - name: temp
        emptyDir:
          sizeLimit: 10Gi
```

```bash
kubectl apply -f job.yaml
```

## Configuration Management

### Environment-Based Configuration

```yaml
# dev-config.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: video-cropper-config-dev
data:
  LOG_LEVEL: "DEBUG"
  ORN_CROP_PRESET: "fast"
  JOB_MESSAGE_LIMIT: "10"

---
# prod-config.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: video-cropper-config-prod
data:
  LOG_LEVEL: "WARNING"
  ORN_CROP_PRESET: "slow"
  JOB_MESSAGE_LIMIT: "1000"
```

### Using Kustomize

```yaml
# kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: video-processing

resources:
  - configmap.yaml
  - secret.yaml
  - job.yaml
  - service.yaml
  - networkpolicy.yaml

configMapGenerator:
  - name: video-cropper-config
    envs:
      - config/.env

secretGenerator:
  - name: video-cropper-secrets
    envs:
      - secrets/.env

images:
  - name: video-cropper
    newName: your-registry.com/video-cropper
    newTag: v1.0.0

replicas:
  - name: video-cropper
    count: 5

patches:
  - target:
      kind: Job
      name: video-cropper
    patch: |-
      - op: replace
        path: /spec/parallelism
        value: 10
```

### Helm Chart Structure

```yaml
# helm/video-cropper/values.yaml
replicaCount: 3

image:
  repository: your-registry.com/video-cropper
  tag: latest
  pullPolicy: IfNotPresent

config:
  s3:
    region: us-east-1
    inputBucket: oriane-contents
    outputBucket: oriane-crops
  rabbitmq:
    host: rabbitmq.messaging.svc.cluster.local
    port: 5672
    queue: video-cropper
  processing:
    messageLimit: 100
    cropProbes: 5
    preset: medium

resources:
  requests:
    cpu: 500m
    memory: 1Gi
  limits:
    cpu: 2000m
    memory: 2Gi

autoscaling:
  enabled: true
  minReplicas: 2
  maxReplicas: 10
  targetCPUUtilizationPercentage: 70

monitoring:
  serviceMonitor:
    enabled: true
```

## Deployment Strategies

### Job-Based Processing (Recommended)

```yaml
# cronjob.yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: video-cropper-scheduled
spec:
  schedule: "*/5 * * * *"  # Every 5 minutes
  concurrencyPolicy: Replace
  jobTemplate:
    spec:
      parallelism: 5
      template:
        spec:
          containers:
          - name: video-cropper
            image: your-registry.com/video-cropper:latest
            env:
            - name: JOB_MESSAGE_LIMIT
              value: "50"
          restartPolicy: OnFailure
```

### Deployment with HPA

```yaml
# deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: video-cropper
spec:
  replicas: 3
  selector:
    matchLabels:
      app: video-cropper
  template:
    metadata:
      labels:
        app: video-cropper
    spec:
      containers:
      - name: video-cropper
        image: your-registry.com/video-cropper:latest
        ports:
        - containerPort: 8080
          name: health
        resources:
          requests:
            cpu: 500m
            memory: 1Gi
          limits:
            cpu: 2000m
            memory: 2Gi

---
# hpa.yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: video-cropper-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: video-cropper
  minReplicas: 2
  maxReplicas: 20
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
  - type: Resource
    resource:
      name: memory
      target:
        type: Utilization
        averageUtilization: 80
  - type: Pods
    pods:
      metric:
        name: rabbitmq_queue_messages_ready
      target:
        type: AverageValue
        averageValue: "30"
```

### Blue-Green Deployment

```bash
# Deploy green version
kubectl apply -f deployment-green.yaml
kubectl wait --for=condition=available --timeout=300s deployment/video-cropper-green

# Switch traffic
kubectl patch service video-cropper -p '{"spec":{"selector":{"version":"green"}}}'

# Remove blue version
kubectl delete deployment video-cropper-blue
```

## Scaling Configuration

### Vertical Pod Autoscaler

```yaml
apiVersion: autoscaling.k8s.io/v1
kind: VerticalPodAutoscaler
metadata:
  name: video-cropper-vpa
spec:
  targetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: video-cropper
  updatePolicy:
    updateMode: "Auto"
  resourcePolicy:
    containerPolicies:
    - containerName: video-cropper
      minAllowed:
        cpu: 250m
        memory: 512Mi
      maxAllowed:
        cpu: 4000m
        memory: 4Gi
```

### KEDA Scaling (Queue-Based)

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: video-cropper-scaler
spec:
  scaleTargetRef:
    name: video-cropper
  minReplicaCount: 1
  maxReplicaCount: 20
  triggers:
  - type: rabbitmq
    metadata:
      host: amqp://user:password@rabbitmq:5672
      queueName: video-cropper
      queueLength: "10"
```

### Pod Disruption Budget

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: video-cropper-pdb
spec:
  minAvailable: 1
  selector:
    matchLabels:
      app: video-cropper
```

## Network Policies

### Restrict Ingress/Egress

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: video-cropper-netpol
spec:
  podSelector:
    matchLabels:
      app: video-cropper
  policyTypes:
  - Ingress
  - Egress
  ingress:
  - from:
    - podSelector:
        matchLabels:
          app: prometheus
    ports:
    - protocol: TCP
      port: 8080
  egress:
  - to:
    - podSelector:
        matchLabels:
          app: rabbitmq
    ports:
    - protocol: TCP
      port: 5672
  - to:
    - namespaceSelector: {}
    ports:
    - protocol: TCP
      port: 443  # S3 HTTPS
  - to:
    - namespaceSelector: {}
    ports:
    - protocol: TCP
      port: 53   # DNS
    - protocol: UDP
      port: 53
```

## Security Best Practices

### Pod Security Policy

```yaml
apiVersion: policy/v1beta1
kind: PodSecurityPolicy
metadata:
  name: video-cropper-psp
spec:
  privileged: false
  allowPrivilegeEscalation: false
  requiredDropCapabilities:
    - ALL
  volumes:
    - 'configMap'
    - 'emptyDir'
    - 'projected'
    - 'secret'
    - 'downwardAPI'
    - 'persistentVolumeClaim'
  runAsUser:
    rule: 'MustRunAsNonRoot'
  seLinux:
    rule: 'RunAsAny'
  fsGroup:
    rule: 'RunAsAny'
  readOnlyRootFilesystem: false
```

### Security Context

```yaml
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    fsGroup: 1000
  containers:
  - name: video-cropper
    securityContext:
      allowPrivilegeEscalation: false
      readOnlyRootFilesystem: true
      capabilities:
        drop:
        - ALL
    volumeMounts:
    - name: tmp
      mountPath: /tmp
    - name: cache
      mountPath: /app/.cache
```

### Service Account with IRSA (AWS)

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: video-cropper-sa
  annotations:
    eks.amazonaws.com/role-arn: arn:aws:iam::123456789012:role/video-cropper-role
```

### Secrets Management with Sealed Secrets

```bash
# Install sealed-secrets controller
kubectl apply -f https://github.com/bitnami-labs/sealed-secrets/releases/download/v0.18.0/controller.yaml

# Create sealed secret
echo -n mypassword | kubectl create secret generic rabbitmq-pwd \
  --dry-run=client \
  --from-file=password=/dev/stdin \
  -o yaml | kubeseal -o yaml > sealed-secret.yaml

kubectl apply -f sealed-secret.yaml
```

## Monitoring Setup

### ServiceMonitor for Prometheus

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: video-cropper-monitor
spec:
  selector:
    matchLabels:
      app: video-cropper
  endpoints:
  - port: health
    path: /metrics
    interval: 30s
```

### Grafana Dashboard ConfigMap

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: video-cropper-dashboard
  labels:
    grafana_dashboard: "1"
data:
  dashboard.json: |
    {
      "dashboard": {
        "title": "Video Cropper Service",
        "panels": [...]
      }
    }
```

### Logging with Fluentd

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: fluentd-config
data:
  fluent.conf: |
    <source>
      @type tail
      path /var/log/containers/video-cropper*.log
      pos_file /var/log/video-cropper.pos
      tag kubernetes.video-cropper
      <parse>
        @type json
      </parse>
    </source>
    
    <match kubernetes.video-cropper>
      @type elasticsearch
      host elasticsearch.elastic.svc.cluster.local
      port 9200
      logstash_format true
      logstash_prefix video-cropper
    </match>
```

## Troubleshooting Deployment

### Common Issues

#### 1. Pods Not Starting

```bash
# Check pod status
kubectl get pods -l app=video-cropper
kubectl describe pod video-cropper-xxxxx

# Check logs
kubectl logs video-cropper-xxxxx --previous

# Check events
kubectl get events --sort-by='.lastTimestamp'
```

#### 2. Image Pull Errors

```bash
# Create image pull secret
kubectl create secret docker-registry regcred \
  --docker-server=your-registry.com \
  --docker-username=user \
  --docker-password=pass \
  --docker-email=email@example.com

# Reference in deployment
spec:
  imagePullSecrets:
  - name: regcred
```

#### 3. Resource Constraints

```bash
# Check resource usage
kubectl top pods -l app=video-cropper
kubectl describe nodes

# Adjust resource requests/limits
kubectl set resources deployment video-cropper \
  --requests=cpu=100m,memory=256Mi \
  --limits=cpu=1000m,memory=1Gi
```

#### 4. Network Connectivity

```bash
# Test RabbitMQ connection
kubectl run -it --rm debug --image=busybox --restart=Never -- \
  nc -zv rabbitmq.messaging.svc.cluster.local 5672

# Test S3 connectivity
kubectl run -it --rm debug --image=amazonlinux --restart=Never -- \
  curl -I https://s3.amazonaws.com
```

### Debugging Tools

```bash
# Port forward for local debugging
kubectl port-forward pod/video-cropper-xxxxx 8080:8080

# Execute commands in pod
kubectl exec -it video-cropper-xxxxx -- /bin/bash

# Copy files from pod
kubectl cp video-cropper-xxxxx:/tmp/debug.log ./debug.log

# Enable debug logging
kubectl set env deployment/video-cropper LOG_LEVEL=DEBUG
```

## Production Checklist

- [ ] Container image scanned for vulnerabilities
- [ ] Resource limits and requests configured
- [ ] Health checks configured
- [ ] Network policies applied
- [ ] Pod security policies/standards enforced
- [ ] Service account with minimal permissions
- [ ] Secrets stored securely (not in code)
- [ ] Monitoring and alerting configured
- [ ] Log aggregation set up
- [ ] Backup and recovery plan
- [ ] Horizontal Pod Autoscaler configured
- [ ] Pod Disruption Budget set
- [ ] Anti-affinity rules for HA
- [ ] Readiness and liveness probes tuned
- [ ] Graceful shutdown handling

## Rollback Procedures

```bash
# Check rollout history
kubectl rollout history deployment/video-cropper

# Rollback to previous version
kubectl rollout undo deployment/video-cropper

# Rollback to specific revision
kubectl rollout undo deployment/video-cropper --to-revision=2

# Monitor rollback
kubectl rollout status deployment/video-cropper
```

## Maintenance Operations

### Scaling Operations

```bash
# Manual scaling
kubectl scale deployment video-cropper --replicas=10

# Pause processing (scale to 0)
kubectl scale deployment video-cropper --replicas=0

# Resume processing
kubectl scale deployment video-cropper --replicas=3
```

### Configuration Updates

```bash
# Update ConfigMap
kubectl edit configmap video-cropper-config

# Restart pods to pick up changes
kubectl rollout restart deployment/video-cropper

# Update specific environment variable
kubectl set env deployment/video-cropper NEW_VAR=value
```

### Draining Nodes

```bash
# Cordon node (prevent new pods)
kubectl cordon node-name

# Drain node (move pods)
kubectl drain node-name --ignore-daemonsets --delete-emptydir-data

# Uncordon node
kubectl uncordon node-name
```
