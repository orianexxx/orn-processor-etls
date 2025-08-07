#!/usr/bin/env python3
"""
Test processor for video-cropper ETL.
Processes the test messages and simulates the ETL pipeline.
"""

import json
import sys
import time
from pathlib import Path
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

# Try to import health server
try:
    from health_server import HealthCheckServer
    HAS_HEALTH_SERVER = True
except ImportError:
    print("[WARNING] Health server module not available")
    HAS_HEALTH_SERVER = False


class VideoProcessorSimulator:
    """Simulates video processing for testing."""
    
    def __init__(self):
        self.processed_count = 0
        self.failed_count = 0
        self.health_server = None
        
        if HAS_HEALTH_SERVER:
            self.health_server = HealthCheckServer(port=8080)
            self.health_server.start()
            self.health_server.set_ready(True)
            print("[INFO] Health check server started on port 8080")
    
    def process_video(self, platform: str, code: str) -> bool:
        """
        Simulate processing a video message with S3 operations.
        
        Args:
            platform: Platform name (e.g., 'instagram')
            code: Video code/ID
            
        Returns:
            True if successful, False otherwise
        """
        # Simulate S3 key structure
        video_id = f"{platform}_{code}"
        input_s3_key = f"videos/{platform}/{code}/original.mp4"
        
        print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Processing message")
        print(f"  Video ID: {video_id}")
        print(f"  Input S3 key: {input_s3_key}")
        
        if self.health_server:
            self.health_server.set_processing(f"{video_id}.mp4")
        
        start_time = time.time()
        
        try:
            # Simulate actual ETL processing steps
            steps = [
                ("Validating message format", 0.2),
                ("Creating temporary directory", 0.1),
                ("Downloading from S3 (oriane-contents)", 1.0),
                ("Analyzing video for black borders", 0.5),
                ("Detecting crop boundaries", 0.4),
                ("Applying FFmpeg crop filter", 1.5),
                ("Optimizing output format", 0.3),
                ("Uploading to S3 (oriane-crops)", 0.8),
                ("Cleaning up temporary files", 0.2),
            ]
            
            for step_name, duration in steps:
                print(f"  ├─ {step_name}...", end="")
                time.sleep(duration)
                print(" ✓")
            
            processing_time = time.time() - start_time
            
            # Simulate output S3 key
            output_s3_key = f"processed/{video_id}/cropped.mp4"
            print(f"  └─ Output S3 key: {output_s3_key}")
            print(f"  └─ Completed in {processing_time:.2f} seconds")
            
            self.processed_count += 1
            if self.health_server:
                self.health_server.record_success(processing_time)
            
            return True
            
        except Exception as e:
            print(f"  └─ ERROR: {e}")
            self.failed_count += 1
            if self.health_server:
                self.health_server.record_failure()
            return False
            
        finally:
            if self.health_server:
                self.health_server.set_processing(None)
    
    def process_messages(self, messages: list) -> dict:
        """
        Process a list of messages.
        
        Args:
            messages: List of message dictionaries
            
        Returns:
            Processing results
        """
        print("\n" + "=" * 70)
        print("VIDEO CROPPER ETL - TEST EXECUTION")
        print("=" * 70)
        print(f"Processing {len(messages)} messages from test_messages.json")
        
        results = []
        
        for i, message in enumerate(messages, 1):
            print(f"\n--- Processing Message {i}/{len(messages)} ---")
            print(f"  Platform: {message.get('platform', 'unknown')}")
            print(f"  Code: {message.get('code', 'unknown')}")
            
            # Simulate message structure as it would come from queue
            queue_message = {
                "video_id": f"{message.get('platform')}_{message.get('code')}",
                "input_s3_key": f"videos/{message.get('platform')}/{message.get('code')}/original.mp4",
                "job_id": f"job_{i}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                "platform": message.get('platform'),
                "code": message.get('code')
            }
            print(f"  Job ID: {queue_message['job_id']}")
            
            success = self.process_video(
                message.get('platform', 'unknown'),
                message.get('code', 'unknown')
            )
            
            results.append({
                "message": message,
                "success": success,
                "timestamp": datetime.now().isoformat()
            })
        
        return {
            "total": len(messages),
            "successful": self.processed_count,
            "failed": self.failed_count,
            "success_rate": (self.processed_count / len(messages) * 100) if messages else 0,
            "results": results
        }
    
    def print_summary(self, results: dict):
        """Print processing summary."""
        print("\n" + "=" * 70)
        print("PROCESSING SUMMARY")
        print("=" * 70)
        print(f"Total messages processed: {results['total']}")
        print(f"Successful: {results['successful']} ✓")
        print(f"Failed: {results['failed']} ✗")
        print(f"Success rate: {results['success_rate']:.1f}%")
        
        if self.health_server:
            metrics = self.health_server.get_metrics()
            print("\n" + "-" * 70)
            print("HEALTH METRICS")
            print("-" * 70)
            print(f"Videos processed: {metrics['processed_videos']}")
            print(f"Videos failed: {metrics['failed_videos']}")
            print(f"Average processing time: {metrics['average_processing_time']:.2f}s")
            print(f"Service uptime: {metrics['uptime_seconds']:.1f}s")
            print(f"Service state: {metrics['state']}")
    
    def cleanup(self):
        """Cleanup resources."""
        if self.health_server:
            print("\n[INFO] Keeping health server running for 10 seconds...")
            print("       Test endpoints:")
            print("       - curl http://localhost:8080/health")
            print("       - curl http://localhost:8080/ready")
            print("       - curl http://localhost:8080/metrics")
            print("       - curl http://localhost:8080/status")
            time.sleep(10)
            self.health_server.stop()
            print("[INFO] Health server stopped")


def main():
    """Main entry point."""
    # Load test messages
    test_file = Path(__file__).parent / "test_messages.json"
    
    if not test_file.exists():
        print(f"ERROR: Test file not found: {test_file}")
        return 1
    
    try:
        with open(test_file, 'r') as f:
            messages = json.load(f)
    except json.JSONDecodeError as e:
        print(f"ERROR: Invalid JSON in test file: {e}")
        return 1
    
    # Process messages
    processor = VideoProcessorSimulator()
    
    try:
        results = processor.process_messages(messages)
        processor.print_summary(results)
        
        # Return exit code based on results
        return 0 if results['failed'] == 0 else 1
        
    except KeyboardInterrupt:
        print("\n[INFO] Test interrupted by user")
        return 130
        
    finally:
        processor.cleanup()


if __name__ == "__main__":
    sys.exit(main())
