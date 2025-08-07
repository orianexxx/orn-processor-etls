"""
Test utilities for video cropper service.

This module provides comprehensive testing utilities including:
- Mock message generators for different scenarios
- Integration test helpers for RabbitMQ and S3
- Test fixtures for common use cases
- Performance benchmarking utilities
- Chaos testing scenarios for resilience validation
"""

import json
import random
import string
import time
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Callable, Tuple
from dataclasses import dataclass, asdict
from contextlib import contextmanager
from unittest.mock import Mock, MagicMock, patch
import threading
import asyncio
import tempfile
import shutil
import os

import boto3
import pika
from moto import mock_aws
from faker import Faker
import numpy as np
import cv2


# Initialize Faker for realistic test data
fake = Faker()


# =====================================================================
# MOCK MESSAGE GENERATORS
# =====================================================================

class MockMessageGenerator:
    """Generate mock messages for testing different scenarios."""
    
    @staticmethod
    def generate_base_message(
        video_id: Optional[str] = None,
        s3_bucket: Optional[str] = None,
        s3_key: Optional[str] = None,
        crop_config: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Generate a base message with common fields."""
        return {
            "video_id": video_id or str(uuid.uuid4()),
            "timestamp": datetime.utcnow().isoformat(),
            "source": {
                "bucket": s3_bucket or "test-input-bucket",
                "key": s3_key or f"videos/{uuid.uuid4()}.mp4"
            },
            "crop_config": crop_config or {
                "x": random.randint(0, 100),
                "y": random.randint(0, 100),
                "width": random.randint(200, 1920),
                "height": random.randint(200, 1080)
            },
            "metadata": {
                "user_id": fake.uuid4(),
                "session_id": fake.uuid4(),
                "request_id": fake.uuid4()
            }
        }
    
    @staticmethod
    def generate_valid_message() -> Dict[str, Any]:
        """Generate a valid message for successful processing."""
        return MockMessageGenerator.generate_base_message()
    
    @staticmethod
    def generate_invalid_message(invalid_type: str = "missing_field") -> Dict[str, Any]:
        """Generate invalid messages for error testing."""
        base_message = MockMessageGenerator.generate_base_message()
        
        if invalid_type == "missing_field":
            del base_message["video_id"]
        elif invalid_type == "invalid_crop":
            base_message["crop_config"]["width"] = -100
        elif invalid_type == "malformed_json":
            return {"malformed": True, "json": None}
        elif invalid_type == "missing_source":
            del base_message["source"]
        elif invalid_type == "invalid_coordinates":
            base_message["crop_config"]["x"] = -50
            base_message["crop_config"]["y"] = -50
        
        return base_message
    
    @staticmethod
    def generate_batch_messages(
        count: int = 10,
        include_invalid: bool = False,
        invalid_ratio: float = 0.1
    ) -> List[Dict[str, Any]]:
        """Generate a batch of messages for load testing."""
        messages = []
        
        for i in range(count):
            if include_invalid and random.random() < invalid_ratio:
                invalid_types = ["missing_field", "invalid_crop", "malformed_json"]
                msg = MockMessageGenerator.generate_invalid_message(
                    random.choice(invalid_types)
                )
            else:
                msg = MockMessageGenerator.generate_valid_message()
            
            messages.append(msg)
        
        return messages
    
    @staticmethod
    def generate_edge_case_messages() -> List[Dict[str, Any]]:
        """Generate messages for edge case testing."""
        edge_cases = []
        
        # Very small crop
        small_crop = MockMessageGenerator.generate_base_message()
        small_crop["crop_config"] = {"x": 0, "y": 0, "width": 1, "height": 1}
        edge_cases.append(small_crop)
        
        # Very large crop
        large_crop = MockMessageGenerator.generate_base_message()
        large_crop["crop_config"] = {"x": 0, "y": 0, "width": 7680, "height": 4320}
        edge_cases.append(large_crop)
        
        # Crop at boundaries
        boundary_crop = MockMessageGenerator.generate_base_message()
        boundary_crop["crop_config"] = {"x": 1920, "y": 1080, "width": 100, "height": 100}
        edge_cases.append(boundary_crop)
        
        # Zero dimensions (should fail)
        zero_crop = MockMessageGenerator.generate_base_message()
        zero_crop["crop_config"] = {"x": 100, "y": 100, "width": 0, "height": 0}
        edge_cases.append(zero_crop)
        
        # Unicode in metadata
        unicode_msg = MockMessageGenerator.generate_base_message()
        unicode_msg["metadata"]["description"] = "视频裁剪测试 🎥"
        edge_cases.append(unicode_msg)
        
        # Very long S3 key
        long_key_msg = MockMessageGenerator.generate_base_message()
        long_key_msg["source"]["key"] = "a" * 1024  # Max S3 key length
        edge_cases.append(long_key_msg)
        
        return edge_cases


# =====================================================================
# INTEGRATION TEST HELPERS
# =====================================================================

class RabbitMQTestHelper:
    """Helper class for RabbitMQ integration testing."""
    
    def __init__(self, host: str = "localhost", port: int = 5672):
        self.host = host
        self.port = port
        self.connection = None
        self.channel = None
    
    def connect(self):
        """Establish connection to RabbitMQ."""
        self.connection = pika.BlockingConnection(
            pika.ConnectionParameters(host=self.host, port=self.port)
        )
        self.channel = self.connection.channel()
    
    def disconnect(self):
        """Close RabbitMQ connection."""
        if self.connection and not self.connection.is_closed:
            self.connection.close()
    
    def setup_test_queues(self, queues: List[str]):
        """Set up test queues."""
        for queue in queues:
            self.channel.queue_declare(queue=queue, durable=True)
    
    def publish_message(self, queue: str, message: Dict[str, Any]):
        """Publish a message to a queue."""
        self.channel.basic_publish(
            exchange='',
            routing_key=queue,
            body=json.dumps(message),
            properties=pika.BasicProperties(delivery_mode=2)
        )
    
    def consume_message(self, queue: str, timeout: int = 5) -> Optional[Dict[str, Any]]:
        """Consume a message from a queue with timeout."""
        method, properties, body = self.channel.basic_get(queue=queue)
        if method:
            self.channel.basic_ack(method.delivery_tag)
            return json.loads(body)
        return None
    
    def purge_queue(self, queue: str):
        """Purge all messages from a queue."""
        self.channel.queue_purge(queue=queue)
    
    @contextmanager
    def test_connection(self):
        """Context manager for test connections."""
        try:
            self.connect()
            yield self
        finally:
            self.disconnect()


class S3TestHelper:
    """Helper class for S3 integration testing."""
    
    def __init__(self, bucket_name: str = "test-bucket"):
        self.bucket_name = bucket_name
        self.s3_client = None
    
    @mock_aws
    def setup_mock_s3(self):
        """Set up mock S3 environment."""
        self.s3_client = boto3.client('s3', region_name='us-east-1')
        self.s3_client.create_bucket(Bucket=self.bucket_name)
    
    def upload_test_video(self, key: str, size_mb: int = 10) -> str:
        """Upload a test video to S3."""
        # Generate random video data
        video_data = os.urandom(size_mb * 1024 * 1024)
        self.s3_client.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=video_data
        )
        return f"s3://{self.bucket_name}/{key}"
    
    def create_test_video_file(self, width: int = 1920, height: int = 1080, 
                              fps: int = 30, duration: int = 5) -> bytes:
        """Create a test video file."""
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        temp_file = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False)
        
        out = cv2.VideoWriter(temp_file.name, fourcc, fps, (width, height))
        
        for frame_num in range(fps * duration):
            # Create a frame with changing colors
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            color = (frame_num % 255, (frame_num * 2) % 255, (frame_num * 3) % 255)
            cv2.rectangle(frame, (0, 0), (width, height), color, -1)
            out.write(frame)
        
        out.release()
        
        with open(temp_file.name, 'rb') as f:
            video_data = f.read()
        
        os.unlink(temp_file.name)
        return video_data
    
    def verify_video_exists(self, key: str) -> bool:
        """Verify a video exists in S3."""
        try:
            self.s3_client.head_object(Bucket=self.bucket_name, Key=key)
            return True
        except:
            return False
    
    def get_video_metadata(self, key: str) -> Dict[str, Any]:
        """Get video metadata from S3."""
        response = self.s3_client.head_object(Bucket=self.bucket_name, Key=key)
        return {
            'size': response['ContentLength'],
            'last_modified': response['LastModified'],
            'metadata': response.get('Metadata', {})
        }
    
    def cleanup_test_data(self, prefix: str = "test/"):
        """Clean up test data from S3."""
        response = self.s3_client.list_objects_v2(
            Bucket=self.bucket_name,
            Prefix=prefix
        )
        
        if 'Contents' in response:
            for obj in response['Contents']:
                self.s3_client.delete_object(
                    Bucket=self.bucket_name,
                    Key=obj['Key']
                )


# =====================================================================
# TEST FIXTURES
# =====================================================================

@dataclass
class VideoTestFixture:
    """Test fixture for video processing scenarios."""
    video_id: str
    input_path: str
    output_path: str
    crop_config: Dict[str, int]
    expected_dimensions: Tuple[int, int]
    metadata: Dict[str, Any]


class TestFixtures:
    """Collection of test fixtures for common scenarios."""
    
    @staticmethod
    def standard_crop_fixture() -> VideoTestFixture:
        """Standard video crop fixture."""
        return VideoTestFixture(
            video_id="test-video-001",
            input_path="s3://input-bucket/videos/test.mp4",
            output_path="s3://output-bucket/videos/test_cropped.mp4",
            crop_config={"x": 100, "y": 100, "width": 720, "height": 480},
            expected_dimensions=(720, 480),
            metadata={"quality": "high", "codec": "h264"}
        )
    
    @staticmethod
    def portrait_crop_fixture() -> VideoTestFixture:
        """Portrait orientation crop fixture."""
        return VideoTestFixture(
            video_id="test-video-002",
            input_path="s3://input-bucket/videos/portrait.mp4",
            output_path="s3://output-bucket/videos/portrait_cropped.mp4",
            crop_config={"x": 0, "y": 0, "width": 1080, "height": 1920},
            expected_dimensions=(1080, 1920),
            metadata={"orientation": "portrait", "aspect_ratio": "9:16"}
        )
    
    @staticmethod
    def square_crop_fixture() -> VideoTestFixture:
        """Square crop fixture."""
        return VideoTestFixture(
            video_id="test-video-003",
            input_path="s3://input-bucket/videos/square.mp4",
            output_path="s3://output-bucket/videos/square_cropped.mp4",
            crop_config={"x": 420, "y": 0, "width": 1080, "height": 1080},
            expected_dimensions=(1080, 1080),
            metadata={"aspect_ratio": "1:1", "platform": "instagram"}
        )
    
    @staticmethod
    def get_all_fixtures() -> List[VideoTestFixture]:
        """Get all available test fixtures."""
        return [
            TestFixtures.standard_crop_fixture(),
            TestFixtures.portrait_crop_fixture(),
            TestFixtures.square_crop_fixture()
        ]
    
    @staticmethod
    def create_mock_processor(fixture: VideoTestFixture) -> Mock:
        """Create a mock video processor from fixture."""
        mock_processor = Mock()
        mock_processor.process_video.return_value = {
            "success": True,
            "output_path": fixture.output_path,
            "dimensions": fixture.expected_dimensions,
            "metadata": fixture.metadata
        }
        return mock_processor


# =====================================================================
# PERFORMANCE BENCHMARKING
# =====================================================================

class PerformanceBenchmark:
    """Performance benchmarking utilities."""
    
    def __init__(self):
        self.metrics = {
            'processing_times': [],
            'memory_usage': [],
            'throughput': [],
            'error_rates': []
        }
    
    @contextmanager
    def measure_time(self, operation_name: str):
        """Measure execution time of an operation."""
        start_time = time.time()
        start_memory = self._get_memory_usage()
        
        try:
            yield
        finally:
            end_time = time.time()
            end_memory = self._get_memory_usage()
            
            duration = end_time - start_time
            memory_delta = end_memory - start_memory
            
            self.metrics['processing_times'].append({
                'operation': operation_name,
                'duration': duration,
                'timestamp': datetime.utcnow().isoformat()
            })
            
            self.metrics['memory_usage'].append({
                'operation': operation_name,
                'memory_delta': memory_delta,
                'timestamp': datetime.utcnow().isoformat()
            })
    
    def _get_memory_usage(self) -> float:
        """Get current memory usage in MB."""
        import psutil
        process = psutil.Process()
        return process.memory_info().rss / 1024 / 1024
    
    def run_load_test(
        self,
        test_function: Callable,
        num_requests: int = 100,
        concurrent_workers: int = 10
    ) -> Dict[str, Any]:
        """Run a load test with concurrent workers."""
        import concurrent.futures
        
        results = {
            'total_requests': num_requests,
            'successful': 0,
            'failed': 0,
            'avg_response_time': 0,
            'min_response_time': float('inf'),
            'max_response_time': 0,
            'requests_per_second': 0
        }
        
        response_times = []
        start_time = time.time()
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrent_workers) as executor:
            futures = []
            for _ in range(num_requests):
                future = executor.submit(self._execute_with_timing, test_function)
                futures.append(future)
            
            for future in concurrent.futures.as_completed(futures):
                success, response_time = future.result()
                response_times.append(response_time)
                
                if success:
                    results['successful'] += 1
                else:
                    results['failed'] += 1
                
                results['min_response_time'] = min(results['min_response_time'], response_time)
                results['max_response_time'] = max(results['max_response_time'], response_time)
        
        total_time = time.time() - start_time
        
        results['avg_response_time'] = sum(response_times) / len(response_times)
        results['requests_per_second'] = num_requests / total_time
        results['error_rate'] = results['failed'] / num_requests
        
        self.metrics['throughput'].append({
            'timestamp': datetime.utcnow().isoformat(),
            'rps': results['requests_per_second']
        })
        
        self.metrics['error_rates'].append({
            'timestamp': datetime.utcnow().isoformat(),
            'rate': results['error_rate']
        })
        
        return results
    
    def _execute_with_timing(self, test_function: Callable) -> Tuple[bool, float]:
        """Execute a function and measure its timing."""
        start_time = time.time()
        try:
            test_function()
            success = True
        except Exception:
            success = False
        
        response_time = time.time() - start_time
        return success, response_time
    
    def run_stress_test(
        self,
        test_function: Callable,
        duration_seconds: int = 60,
        ramp_up_time: int = 10,
        max_workers: int = 50
    ) -> Dict[str, Any]:
        """Run a stress test with gradually increasing load."""
        results = {
            'duration': duration_seconds,
            'max_workers': max_workers,
            'total_requests': 0,
            'successful': 0,
            'failed': 0,
            'breakdown_point': None
        }
        
        start_time = time.time()
        current_workers = 1
        
        while time.time() - start_time < duration_seconds:
            # Gradually increase workers
            if time.time() - start_time < ramp_up_time:
                progress = (time.time() - start_time) / ramp_up_time
                current_workers = int(1 + (max_workers - 1) * progress)
            else:
                current_workers = max_workers
            
            # Run mini load test
            mini_results = self.run_load_test(
                test_function,
                num_requests=current_workers * 2,
                concurrent_workers=current_workers
            )
            
            results['total_requests'] += mini_results['total_requests']
            results['successful'] += mini_results['successful']
            results['failed'] += mini_results['failed']
            
            # Check for breakdown point
            if mini_results['error_rate'] > 0.1 and results['breakdown_point'] is None:
                results['breakdown_point'] = {
                    'workers': current_workers,
                    'error_rate': mini_results['error_rate'],
                    'timestamp': time.time() - start_time
                }
            
            time.sleep(1)  # Brief pause between iterations
        
        return results
    
    def generate_report(self) -> Dict[str, Any]:
        """Generate a performance report."""
        report = {
            'summary': {
                'total_operations': len(self.metrics['processing_times']),
                'avg_processing_time': 0,
                'avg_memory_usage': 0,
                'avg_throughput': 0,
                'avg_error_rate': 0
            },
            'details': self.metrics
        }
        
        if self.metrics['processing_times']:
            report['summary']['avg_processing_time'] = sum(
                m['duration'] for m in self.metrics['processing_times']
            ) / len(self.metrics['processing_times'])
        
        if self.metrics['memory_usage']:
            report['summary']['avg_memory_usage'] = sum(
                m['memory_delta'] for m in self.metrics['memory_usage']
            ) / len(self.metrics['memory_usage'])
        
        if self.metrics['throughput']:
            report['summary']['avg_throughput'] = sum(
                m['rps'] for m in self.metrics['throughput']
            ) / len(self.metrics['throughput'])
        
        if self.metrics['error_rates']:
            report['summary']['avg_error_rate'] = sum(
                m['rate'] for m in self.metrics['error_rates']
            ) / len(self.metrics['error_rates'])
        
        return report


# =====================================================================
# CHAOS TESTING
# =====================================================================

class ChaosTestingScenarios:
    """Chaos testing scenarios for resilience validation."""
    
    @staticmethod
    def network_latency_injection(min_delay: float = 0.1, max_delay: float = 2.0):
        """Inject random network latency."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                delay = random.uniform(min_delay, max_delay)
                time.sleep(delay)
                return func(*args, **kwargs)
            return wrapper
        return decorator
    
    @staticmethod
    def random_failure_injection(failure_rate: float = 0.1):
        """Inject random failures."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                if random.random() < failure_rate:
                    raise Exception(f"Chaos: Random failure injected")
                return func(*args, **kwargs)
            return wrapper
        return decorator
    
    @staticmethod
    def resource_exhaustion(resource_type: str = "memory"):
        """Simulate resource exhaustion."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                if resource_type == "memory":
                    # Allocate large memory block
                    _ = bytearray(100 * 1024 * 1024)  # 100MB
                elif resource_type == "cpu":
                    # CPU intensive operation
                    for _ in range(1000000):
                        _ = sum(i * i for i in range(100))
                elif resource_type == "disk":
                    # Create temporary large file
                    with tempfile.NamedTemporaryFile(delete=True) as tmp:
                        tmp.write(os.urandom(50 * 1024 * 1024))  # 50MB
                
                return func(*args, **kwargs)
            return wrapper
        return decorator
    
    @staticmethod
    def connection_drop_simulation(drop_probability: float = 0.05):
        """Simulate connection drops."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                result = func(*args, **kwargs)
                if random.random() < drop_probability:
                    raise ConnectionError("Chaos: Connection dropped")
                return result
            return wrapper
        return decorator
    
    @staticmethod
    def data_corruption(corruption_rate: float = 0.01):
        """Simulate data corruption."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                result = func(*args, **kwargs)
                
                if isinstance(result, dict) and random.random() < corruption_rate:
                    # Corrupt a random field
                    keys = list(result.keys())
                    if keys:
                        corrupt_key = random.choice(keys)
                        result[corrupt_key] = "CORRUPTED_DATA"
                
                return result
            return wrapper
        return decorator
    
    @staticmethod
    def timeout_simulation(timeout_probability: float = 0.05, timeout_duration: float = 30.0):
        """Simulate timeout scenarios."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                if random.random() < timeout_probability:
                    time.sleep(timeout_duration)
                    raise TimeoutError("Chaos: Operation timed out")
                return func(*args, **kwargs)
            return wrapper
        return decorator
    
    @staticmethod
    def service_degradation(degradation_factor: float = 0.5):
        """Simulate service degradation."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                # Add artificial delay to simulate degradation
                base_delay = 0.1
                degraded_delay = base_delay / degradation_factor
                time.sleep(degraded_delay)
                
                # Randomly fail some percentage of requests
                if random.random() < (1 - degradation_factor) * 0.1:
                    raise Exception("Chaos: Service degraded, request failed")
                
                return func(*args, **kwargs)
            return wrapper
        return decorator
    
    @staticmethod
    def cascading_failure(initial_failure_rate: float = 0.01, cascade_probability: float = 0.3):
        """Simulate cascading failures."""
        failure_count = [0]  # Use list to maintain state
        
        def decorator(func):
            def wrapper(*args, **kwargs):
                # Calculate current failure rate based on cascade
                current_failure_rate = initial_failure_rate * (1 + failure_count[0] * cascade_probability)
                
                if random.random() < current_failure_rate:
                    failure_count[0] += 1
                    raise Exception(f"Chaos: Cascading failure #{failure_count[0]}")
                
                # Reset counter occasionally
                if random.random() < 0.1:
                    failure_count[0] = max(0, failure_count[0] - 1)
                
                return func(*args, **kwargs)
            return wrapper
        return decorator


class ChaosTestRunner:
    """Runner for chaos testing scenarios."""
    
    def __init__(self, target_function: Callable):
        self.target_function = target_function
        self.results = []
    
    def run_chaos_suite(self, iterations: int = 100) -> Dict[str, Any]:
        """Run a complete chaos testing suite."""
        scenarios = [
            ("Network Latency", ChaosTestingScenarios.network_latency_injection()),
            ("Random Failures", ChaosTestingScenarios.random_failure_injection(0.1)),
            ("Resource Exhaustion", ChaosTestingScenarios.resource_exhaustion("memory")),
            ("Connection Drops", ChaosTestingScenarios.connection_drop_simulation(0.05)),
            ("Data Corruption", ChaosTestingScenarios.data_corruption(0.01)),
            ("Timeouts", ChaosTestingScenarios.timeout_simulation(0.05)),
            ("Service Degradation", ChaosTestingScenarios.service_degradation(0.5)),
            ("Cascading Failures", ChaosTestingScenarios.cascading_failure(0.01, 0.3))
        ]
        
        results = {
            'total_iterations': iterations,
            'scenarios': {}
        }
        
        for scenario_name, scenario_decorator in scenarios:
            print(f"Running chaos scenario: {scenario_name}")
            
            # Apply chaos decorator to target function
            chaos_function = scenario_decorator(self.target_function)
            
            scenario_results = {
                'successful': 0,
                'failed': 0,
                'errors': []
            }
            
            for _ in range(iterations):
                try:
                    chaos_function()
                    scenario_results['successful'] += 1
                except Exception as e:
                    scenario_results['failed'] += 1
                    error_type = type(e).__name__
                    if error_type not in scenario_results['errors']:
                        scenario_results['errors'].append(error_type)
            
            scenario_results['resilience_score'] = scenario_results['successful'] / iterations
            results['scenarios'][scenario_name] = scenario_results
        
        # Calculate overall resilience score
        results['overall_resilience_score'] = sum(
            s['resilience_score'] for s in results['scenarios'].values()
        ) / len(scenarios)
        
        return results
    
    def run_recovery_test(self, failure_injection_func: Callable, 
                          recovery_func: Callable, test_duration: int = 60) -> Dict[str, Any]:
        """Test system recovery after failures."""
        results = {
            'failures_injected': 0,
            'successful_recoveries': 0,
            'recovery_times': [],
            'test_duration': test_duration
        }
        
        start_time = time.time()
        
        while time.time() - start_time < test_duration:
            # Inject failure
            try:
                failure_injection_func()
                results['failures_injected'] += 1
            except:
                pass  # Failure injection itself might fail
            
            # Attempt recovery
            recovery_start = time.time()
            try:
                recovery_func()
                recovery_time = time.time() - recovery_start
                results['successful_recoveries'] += 1
                results['recovery_times'].append(recovery_time)
            except:
                pass  # Recovery might fail
            
            time.sleep(1)  # Brief pause between iterations
        
        if results['recovery_times']:
            results['avg_recovery_time'] = sum(results['recovery_times']) / len(results['recovery_times'])
            results['max_recovery_time'] = max(results['recovery_times'])
            results['min_recovery_time'] = min(results['recovery_times'])
        
        results['recovery_rate'] = (
            results['successful_recoveries'] / results['failures_injected']
            if results['failures_injected'] > 0 else 0
        )
        
        return results


# =====================================================================
# UTILITY FUNCTIONS
# =====================================================================

def create_test_environment():
    """Create a complete test environment."""
    env = {
        'rabbitmq': RabbitMQTestHelper(),
        's3': S3TestHelper(),
        'message_generator': MockMessageGenerator(),
        'fixtures': TestFixtures(),
        'benchmark': PerformanceBenchmark(),
        'chaos': ChaosTestRunner(lambda: None)  # Placeholder function
    }
    return env


def cleanup_test_environment(env: Dict[str, Any]):
    """Clean up test environment."""
    if 'rabbitmq' in env:
        env['rabbitmq'].disconnect()
    
    if 's3' in env:
        env['s3'].cleanup_test_data()


@contextmanager
def test_context():
    """Context manager for test execution."""
    env = create_test_environment()
    try:
        yield env
    finally:
        cleanup_test_environment(env)


def generate_test_report(
    benchmark_results: Dict[str, Any],
    chaos_results: Dict[str, Any]
) -> str:
    """Generate a comprehensive test report."""
    report = []
    report.append("=" * 60)
    report.append("VIDEO CROPPER SERVICE TEST REPORT")
    report.append("=" * 60)
    report.append(f"Generated: {datetime.utcnow().isoformat()}")
    report.append("")
    
    # Performance Benchmark Results
    report.append("PERFORMANCE BENCHMARKS")
    report.append("-" * 40)
    if benchmark_results:
        report.append(f"Total Operations: {benchmark_results['summary']['total_operations']}")
        report.append(f"Avg Processing Time: {benchmark_results['summary']['avg_processing_time']:.3f}s")
        report.append(f"Avg Memory Usage: {benchmark_results['summary']['avg_memory_usage']:.2f}MB")
        report.append(f"Avg Throughput: {benchmark_results['summary']['avg_throughput']:.2f} req/s")
        report.append(f"Avg Error Rate: {benchmark_results['summary']['avg_error_rate']:.2%}")
    report.append("")
    
    # Chaos Testing Results
    report.append("CHAOS TESTING RESULTS")
    report.append("-" * 40)
    if chaos_results:
        report.append(f"Total Iterations: {chaos_results['total_iterations']}")
        report.append(f"Overall Resilience Score: {chaos_results['overall_resilience_score']:.2%}")
        report.append("")
        report.append("Scenario Results:")
        for scenario, results in chaos_results['scenarios'].items():
            report.append(f"  {scenario}:")
            report.append(f"    - Resilience Score: {results['resilience_score']:.2%}")
            report.append(f"    - Failures: {results['failed']}")
    
    report.append("")
    report.append("=" * 60)
    
    return "\n".join(report)


# =====================================================================
# EXAMPLE USAGE
# =====================================================================

if __name__ == "__main__":
    # Example: Run a complete test suite
    with test_context() as env:
        # Generate test messages
        messages = env['message_generator'].generate_batch_messages(100, include_invalid=True)
        print(f"Generated {len(messages)} test messages")
        
        # Run performance benchmark
        def sample_processing():
            time.sleep(random.uniform(0.01, 0.1))
            if random.random() < 0.05:
                raise Exception("Random processing error")
        
        benchmark_results = env['benchmark'].run_load_test(
            sample_processing,
            num_requests=50,
            concurrent_workers=5
        )
        
        # Run chaos tests
        env['chaos'].target_function = sample_processing
        chaos_results = env['chaos'].run_chaos_suite(iterations=20)
        
        # Generate report
        report = generate_test_report(
            env['benchmark'].generate_report(),
            chaos_results
        )
        print(report)
