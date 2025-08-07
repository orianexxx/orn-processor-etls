# Video Cropper Kubernetes Deployment

This directory contains Kubernetes manifests for deploying the video-cropper ETL job.

## Directory Structure

```
k8s/
├── namespace.yaml       # Namespace, ResourceQuota, and LimitRange
├── job.yaml            # Kubernetes Job with completion count
├── configmap.yaml      # Environment configuration
├── secret.yaml         # Template for sensitive credentials
├── hpa.yaml           # Horizontal Pod Autoscaler (queue-based scaling)
├── pdb.yaml           # Pod Disruption Budget for controlled rollouts
├── service.yaml       # Service for metrics and health endpoints
├── networkpolicy.yaml # Network security policies
├── kustomization.yaml # Kustomize configuration
└── README.md          # This file
```

## Prerequisites

1. Kubernetes cluster (1.23+)
2. kubectl configured
3. (Optional) KEDA installed for advanced queue-based scaling
4. (Optional) Prometheus for metrics-based scaling

## Configuration

### 1. Secrets Setup

Copy the secret template and fill in your credentials:

```bash
cp secret.yaml secret.prod.yaml
# Edit secret.prod.yaml with your actual credentials
# DO NOT commit secret.prod.yaml to version control
```

Or create secrets from .env file:

```bash
kubectl create secret generic video-cropper-secrets \
  --from-env-file=../.env \
  --namespace=video-processing
```

### 2. ConfigMap Customization

Edit `configmap.yaml` to adjust:
- Queue configuration (RabbitMQ/SQS/Redis)
- Storage settings (S3/MinIO)
- Video processing parameters
- Resource limits

### 3. Job Configuration

Modify `job.yaml` to set:
- `completions`: Total number of videos to process
- `parallelism`: Number of concurrent pods
- `resources`: CPU/memory requests and limits
- `image`: Your container registry and image tag

## Deployment

### Using kubectl

```bash
# Create namespace and resource quotas
kubectl apply -f namespace.yaml

# Deploy configuration
kubectl apply -f configmap.yaml
kubectl apply -f secret.yaml  # Use your modified version

# Deploy the job
kubectl apply -f job.yaml

# Setup autoscaling and policies
kubectl apply -f hpa.yaml
kubectl apply -f pdb.yaml

# Deploy services and network policies
kubectl apply -f service.yaml
kubectl apply -f networkpolicy.yaml
```

### Using Kustomize

```bash
# Deploy all resources at once
kubectl apply -k .

# Or build and review first
kustomize build . | kubectl diff -f -
kustomize build . | kubectl apply -f -
```

### For different environments

Create overlays for each environment:

```bash
mkdir -p overlays/{dev,staging,prod}

# Create environment-specific kustomization.yaml
cat > overlays/dev/kustomization.yaml <<EOF
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
bases:
- ../../
namespace: video-processing-dev
patchesStrategicMerge:
- resource-patch.yaml
EOF

# Deploy to specific environment
kubectl apply -k overlays/dev/
```

## Monitoring

### Check Job Status

```bash
# View job status
kubectl get jobs -n video-processing

# View pod status
kubectl get pods -n video-processing -l app=video-cropper

# Check logs
kubectl logs -n video-processing -l app=video-cropper --tail=100 -f

# Check HPA status
kubectl get hpa -n video-processing

# View metrics
kubectl top pods -n video-processing -l app=video-cropper
```

### Prometheus Metrics

The job exposes metrics on port 8080 at `/metrics`:
- `video_processing_queue_depth`
- `video_processing_rate`
- `video_processing_errors`
- `video_processing_duration`

### Health Endpoints

- `/health` - Liveness probe
- `/ready` - Readiness probe
- `/metrics` - Prometheus metrics

## Scaling

### Manual Scaling

```bash
# Scale job parallelism
kubectl patch job video-cropper-job -n video-processing \
  -p '{"spec":{"parallelism":5}}'
```

### Automatic Scaling

The HPA automatically scales based on:
1. CPU utilization (70%)
2. Memory utilization (80%)
3. Queue depth (10 messages per pod)
4. Custom metrics

### KEDA Scaling

If using KEDA, the ScaledJob will:
- Scale to zero when no messages
- Scale up to 50 concurrent jobs
- Monitor RabbitMQ/SQS/Redis queue depth

## Troubleshooting

### Common Issues

1. **Pods not starting**
   ```bash
   kubectl describe pod <pod-name> -n video-processing
   kubectl logs <pod-name> -n video-processing --previous
   ```

2. **Image pull errors**
   ```bash
   # Check if image exists
   kubectl get pods -n video-processing -o jsonpath='{.items[*].spec.containers[*].image}'
   
   # Check imagePullSecrets
   kubectl get secret -n video-processing
   ```

3. **Resource limits**
   ```bash
   # Check resource quota
   kubectl describe resourcequota -n video-processing
   
   # Check limit ranges
   kubectl describe limitrange -n video-processing
   ```

4. **Network connectivity**
   ```bash
   # Test network policy
   kubectl run test-pod --rm -i --tty --image=busybox -n video-processing -- sh
   ```

5. **Queue connection issues**
   ```bash
   # Check queue credentials
   kubectl get secret video-cropper-secrets -n video-processing -o yaml
   
   # Test connectivity
   kubectl exec -it <pod-name> -n video-processing -- nc -zv rabbitmq.messaging.svc.cluster.local 5672
   ```

## Cleanup

```bash
# Delete the job
kubectl delete job video-cropper-job -n video-processing

# Delete all resources
kubectl delete -k .

# Delete namespace (removes everything)
kubectl delete namespace video-processing
```

## Production Checklist

- [ ] Update container image tag
- [ ] Configure proper resource limits
- [ ] Set up monitoring and alerting
- [ ] Configure backup and disaster recovery
- [ ] Enable network policies
- [ ] Set up pod disruption budgets
- [ ] Configure autoscaling policies
- [ ] Enable security scanning
- [ ] Set up log aggregation
- [ ] Configure distributed tracing
- [ ] Test rollback procedures
- [ ] Document runbooks

## Contributors

Alex Colls
