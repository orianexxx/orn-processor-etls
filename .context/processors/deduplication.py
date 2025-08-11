"""
Deduplication processor for the OrianeExtractionSDK

This processor handles frame deduplication using perceptual hashing.
"""

import cv2
import numpy as np
from pathlib import Path
from typing import List, Set
from concurrent.futures import ThreadPoolExecutor, as_completed

from ..config import SDKConfig
from ..exceptions import VideoProcessingError
from ..utils import get_logger, profile_operation

logger = get_logger(__name__)


class DeduplicationProcessor:
    """Processor for frame deduplication"""
    
    def __init__(self, config: SDKConfig):
        self.config = config
        self.hash_threshold = 5  # Hamming distance threshold for duplicates
    
    @profile_operation
    def remove_duplicates(self, frame_paths: List[Path]) -> List[Path]:
        """
        Remove duplicate frames using perceptual hashing
        
        Args:
            frame_paths: List of frame paths to deduplicate
            
        Returns:
            List of unique frame paths
        """
        if not frame_paths:
            return []
        
        logger.info(f"🔄 [dedup] Starting deduplication of {len(frame_paths)} frames")
        
        # Compute perceptual hashes for all frames
        frame_hashes = self._compute_frame_hashes(frame_paths)
        
        # Find unique frames
        unique_frames = []
        seen_hashes = set()
        
        for frame_path, frame_hash in zip(frame_paths, frame_hashes):
            if frame_hash is None:
                continue
                
            # Check if this hash is similar to any seen hash
            is_duplicate = False
            for seen_hash in seen_hashes:
                if self._hamming_distance(frame_hash, seen_hash) <= self.hash_threshold:
                    is_duplicate = True
                    break
            
            if not is_duplicate:
                unique_frames.append(frame_path)
                seen_hashes.add(frame_hash)
        
        removed_count = len(frame_paths) - len(unique_frames)
        logger.info(f"✅ [dedup] Removed {removed_count} duplicate frames, kept {len(unique_frames)}")
        
        return unique_frames
    
    def _compute_frame_hashes(self, frame_paths: List[Path]) -> List[bytes]:
        """Compute perceptual hashes for all frames"""
        hashes = [None] * len(frame_paths)
        
        # Use threading for I/O bound hash computation
        with ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
            future_to_idx = {
                executor.submit(self._compute_perceptual_hash, frame_path): idx
                for idx, frame_path in enumerate(frame_paths)
            }
            
            for future in as_completed(future_to_idx):
                idx = future_to_idx[future]
                try:
                    hashes[idx] = future.result()
                except Exception as e:
                    logger.warning(f"Failed to compute hash for {frame_paths[idx]}: {e}")
                    hashes[idx] = None
        
        return hashes
    
    def _compute_perceptual_hash(self, frame_path: Path) -> bytes:
        """
        Compute perceptual hash for a single frame
        
        Args:
            frame_path: Path to the frame image
            
        Returns:
            Perceptual hash as bytes
        """
        try:
            # Read image
            img = cv2.imread(str(frame_path))
            if img is None:
                return None
            
            # Convert to grayscale
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            
            # Resize to 8x8 for hash computation
            resized = cv2.resize(gray, (8, 8), interpolation=cv2.INTER_AREA)
            
            # Compute average
            avg = np.mean(resized)
            
            # Create hash based on whether each pixel is above/below average
            hash_bits = []
            for row in resized:
                for pixel in row:
                    hash_bits.append(1 if pixel > avg else 0)
            
            # Convert to bytes
            hash_bytes = bytearray()
            for i in range(0, len(hash_bits), 8):
                byte_bits = hash_bits[i:i+8]
                if len(byte_bits) < 8:
                    byte_bits.extend([0] * (8 - len(byte_bits)))
                
                byte_value = 0
                for j, bit in enumerate(byte_bits):
                    byte_value |= (bit << (7 - j))
                
                hash_bytes.append(byte_value)
            
            return bytes(hash_bytes)
            
        except Exception as e:
            logger.warning(f"Failed to compute hash for {frame_path}: {e}")
            return None
    
    def _hamming_distance(self, hash1: bytes, hash2: bytes) -> int:
        """
        Calculate Hamming distance between two hashes
        
        Args:
            hash1: First hash
            hash2: Second hash
            
        Returns:
            Hamming distance
        """
        if hash1 is None or hash2 is None:
            return float('inf')
        
        if len(hash1) != len(hash2):
            return float('inf')
        
        distance = 0
        for b1, b2 in zip(hash1, hash2):
            # XOR and count set bits
            xor_result = b1 ^ b2
            distance += bin(xor_result).count('1')
        
        return distance
    
    def remove_duplicates_advanced(
        self, 
        frame_paths: List[Path], 
        threshold: float = 0.95
    ) -> List[Path]:
        """
        Advanced deduplication using structural similarity
        
        Args:
            frame_paths: List of frame paths to deduplicate
            threshold: SSIM threshold for considering frames as duplicates
            
        Returns:
            List of unique frame paths
        """
        if not frame_paths:
            return []
        
        logger.info(f"🔄 [dedup] Starting advanced deduplication of {len(frame_paths)} frames")
        
        unique_frames = []
        reference_images = []
        
        for frame_path in frame_paths:
            try:
                # Read current frame
                img = cv2.imread(str(frame_path))
                if img is None:
                    continue
                
                # Convert to grayscale for comparison
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                
                # Check similarity with existing reference images
                is_duplicate = False
                for ref_img in reference_images:
                    if self._structural_similarity(gray, ref_img) > threshold:
                        is_duplicate = True
                        break
                
                if not is_duplicate:
                    unique_frames.append(frame_path)
                    reference_images.append(gray)
                    
                    # Limit number of reference images to prevent memory issues
                    if len(reference_images) > 100:
                        reference_images = reference_images[-50:]  # Keep only recent ones
                        
            except Exception as e:
                logger.warning(f"Error processing frame {frame_path}: {e}")
                continue
        
        removed_count = len(frame_paths) - len(unique_frames)
        logger.info(f"✅ [dedup] Advanced deduplication removed {removed_count} frames, kept {len(unique_frames)}")
        
        return unique_frames
    
    def _structural_similarity(self, img1: np.ndarray, img2: np.ndarray) -> float:
        """
        Calculate structural similarity between two images
        
        Args:
            img1: First image
            img2: Second image
            
        Returns:
            SSIM score (0-1)
        """
        try:
            # Resize images to same size if needed
            if img1.shape != img2.shape:
                h, w = min(img1.shape[0], img2.shape[0]), min(img1.shape[1], img2.shape[1])
                img1 = cv2.resize(img1, (w, h))
                img2 = cv2.resize(img2, (w, h))
            
            # Convert to float32
            img1 = img1.astype(np.float32)
            img2 = img2.astype(np.float32)
            
            # Calculate means
            mu1 = np.mean(img1)
            mu2 = np.mean(img2)
            
            # Calculate variances and covariance
            sigma1_sq = np.var(img1)
            sigma2_sq = np.var(img2)
            sigma12 = np.mean((img1 - mu1) * (img2 - mu2))
            
            # SSIM constants
            c1 = (0.01 * 255) ** 2
            c2 = (0.03 * 255) ** 2
            
            # Calculate SSIM
            numerator = (2 * mu1 * mu2 + c1) * (2 * sigma12 + c2)
            denominator = (mu1 ** 2 + mu2 ** 2 + c1) * (sigma1_sq + sigma2_sq + c2)
            
            ssim = numerator / denominator
            return max(0, min(1, ssim))  # Clamp to [0, 1]
            
        except Exception as e:
            logger.warning(f"Error calculating SSIM: {e}")
            return 0.0
    
    def get_duplicate_statistics(self, frame_paths: List[Path]) -> dict:
        """
        Get statistics about duplicates without removing them
        
        Args:
            frame_paths: List of frame paths to analyze
            
        Returns:
            Dictionary with duplicate statistics
        """
        if not frame_paths:
            return {"total_frames": 0, "unique_frames": 0, "duplicate_frames": 0}
        
        # Compute hashes
        frame_hashes = self._compute_frame_hashes(frame_paths)
        
        # Find unique frames
        unique_count = 0
        seen_hashes = set()
        
        for frame_hash in frame_hashes:
            if frame_hash is None:
                continue
                
            is_duplicate = False
            for seen_hash in seen_hashes:
                if self._hamming_distance(frame_hash, seen_hash) <= self.hash_threshold:
                    is_duplicate = True
                    break
            
            if not is_duplicate:
                unique_count += 1
                seen_hashes.add(frame_hash)
        
        return {
            "total_frames": len(frame_paths),
            "unique_frames": unique_count,
            "duplicate_frames": len(frame_paths) - unique_count,
            "duplicate_percentage": ((len(frame_paths) - unique_count) / len(frame_paths)) * 100
        }
