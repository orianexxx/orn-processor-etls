"""
Embedding processor for the OrianeExtractionSDK

This processor handles embedding inference using CLIP models.
"""

import torch
import numpy as np
from pathlib import Path
from typing import List, Optional, Dict, Any
from PIL import Image
import logging
import warnings
from contextlib import contextmanager

from ..config import SDKConfig
from ..exceptions import EmbeddingError
from ..utils import get_logger, profile_operation

logger = get_logger(__name__)


class EmbeddingProcessor:
    """Processor for embedding inference"""
    
    def __init__(self, config: SDKConfig):
        self.config = config
        self.model = None
        self.processor = None
        self.device = None
        # Indicates whether we need to truncate 1024-dimensional embeddings to 512
        self._needs_truncation: bool = False
        self._load_model()
    
    def _load_model(self) -> None:
        """Load the embedding model"""
        try:
            # Determine device
            if torch.cuda.is_available() and self.config.model_device == "cuda":
                self.device = torch.device("cuda")
                logger.info(f"🚀 [embed] Using CUDA device: {torch.cuda.get_device_name()}")
            elif torch.backends.mps.is_available() and self.config.model_device == "mps":
                self.device = torch.device("mps")
                logger.info("🚀 [embed] Using MPS device")
            else:
                self.device = torch.device("cpu")
                logger.info("🚀 [embed] Using CPU device")
            
            # Load model based on configuration
            if "jina-clip" in self.config.model_name.lower():
                self._load_jina_clip_model()
            else:
                self._load_huggingface_model()

            # Validate embedding dimension after model is loaded
            self._validate_embedding_dimension()
                
        except Exception as e:
            logger.error(f"❌ [embed] Failed to load model: {e}")
            raise EmbeddingError(f"Failed to load embedding model: {e}")
    
    def _load_jina_clip_model(self) -> None:
        """Load Jina CLIP model"""
        try:
            import transformers
            from transformers import AutoModel, AutoProcessor
            
            logger.info(f"🔄 [embed] Loading Jina CLIP model: {self.config.model_name}")
            
            self.model = AutoModel.from_pretrained(
                self.config.model_name,
                trust_remote_code=True,
                torch_dtype=torch.float16 if self.device.type == "cuda" else torch.float32
            ).to(self.device)
            
            self.processor = AutoProcessor.from_pretrained(
                self.config.model_name,
                trust_remote_code=True,
                use_fast=True
            )
            
            self.model.eval()
            logger.info("✅ [embed] Jina CLIP model loaded successfully")
            
        except ImportError as e:
            raise EmbeddingError(f"transformers library not installed. Install with: pip install transformers. Error: {e}")
        except Exception as e:
            raise EmbeddingError(f"Failed to load Jina CLIP model: {e}")
    
    def _load_huggingface_model(self) -> None:
        """Load generic HuggingFace CLIP model"""
        try:
            from transformers import CLIPModel, CLIPProcessor
            
            logger.info(f"🔄 [embed] Loading HuggingFace CLIP model: {self.config.model_name}")
            
            self.model = CLIPModel.from_pretrained(self.config.model_name).to(self.device)
            self.processor = CLIPProcessor.from_pretrained(self.config.model_name)
            
            self.model.eval()
            logger.info("✅ [embed] HuggingFace CLIP model loaded successfully")
            
        except ImportError:
            raise EmbeddingError("transformers library not installed. Install with: pip install transformers")
        except Exception as e:
            raise EmbeddingError(f"Failed to load HuggingFace CLIP model: {e}")
    
    @profile_operation
    def encode_frames(self, frame_paths: List[Path]) -> List[List[float]]:
        """
        Encode frames to embeddings
        
        Args:
            frame_paths: List of frame paths to encode
            
        Returns:
            List of embedding vectors
        """
        if not frame_paths:
            return []
        
        logger.info(f"🔄 [embed] Encoding {len(frame_paths)} frames")
        
        try:
            # Load and preprocess images
            images = []
            valid_indices = []
            
            for idx, frame_path in enumerate(frame_paths):
                try:
                    image = Image.open(frame_path).convert("RGB")
                    images.append(image)
                    valid_indices.append(idx)
                except Exception as e:
                    logger.warning(f"Failed to load image {frame_path}: {e}")
                    continue
            
            if not images:
                return []
            
            # Process in batches to avoid memory issues
            batch_size = min(self.config.model_batch_size, len(images))
            all_embeddings = []
            
            for i in range(0, len(images), batch_size):
                batch_images = images[i:i + batch_size]
                batch_embeddings = self._encode_batch(batch_images)
                all_embeddings.extend(batch_embeddings)
            
            # Create result list with None for failed images
            result = [None] * len(frame_paths)
            for i, embedding in enumerate(all_embeddings):
                if i < len(valid_indices):
                    result[valid_indices[i]] = embedding
            
            # Filter out None values
            result = [emb for emb in result if emb is not None]
            
            logger.info(f"✅ [embed] Generated {len(result)} embeddings")
            return result
            
        except Exception as e:
            logger.error(f"❌ [embed] Failed to encode frames: {e}")
            raise EmbeddingError(f"Failed to encode frames: {e}")
    
    def _validate_embedding_dimension(self) -> None:
        """Ensure model output matches configured embedding dimension.
        If the model outputs 1024-dimensional vectors but the configuration expects
        a different size, raise a clear error so that the user can adjust their
        configuration or choose a compatible model.
        """
        try:
            actual_dim = self.get_embedding_dimension()
            expected_dim = self.config.embedding_dim
            if actual_dim != expected_dim:
                # Allow automatic fallback when the model outputs 1024-D while schema expects 512-D
                if actual_dim == 1024 and expected_dim == 512:
                    logger.info("Model outputs 1024-dimensional embeddings but schema expects 512. "
                                "Will truncate vectors to first 512 dimensions.")
                    self._needs_truncation = True
                else:
                    raise EmbeddingError(
                        f"Embedding dimension mismatch: model outputs {actual_dim} but configuration "
                        f"expects {expected_dim}."
                    )
        except EmbeddingError:
            raise
        except Exception as e:
            logger.warning(f"Failed to validate embedding dimension: {e}")

    def _encode_batch(self, images: List[Image.Image]) -> List[List[float]]:
        """Encode a batch of images"""
        try:
            with torch.no_grad():
                # Preprocess images
                if "jina-clip" in self.config.model_name.lower():
                    inputs = self.processor(images=images, return_tensors="pt").to(self.device)
                    image_features = self.model.get_image_features(**inputs)
                else:
                    inputs = self.processor(images=images, return_tensors="pt").to(self.device)
                    image_features = self.model.get_image_features(**inputs)
                
                # Truncate 1024→512 when required (before normalisation for correct scaling)
                if self._needs_truncation:
                    image_features = image_features[..., :self.config.embedding_dim]
                    logger.info("Truncated 1024→512 to match schema")

                # Normalize embeddings
                image_features = image_features / image_features.norm(dim=-1, keepdim=True)
                
                # Convert to CPU and list
                embeddings = image_features.cpu().float().numpy().tolist()
                
            return embeddings
            
        except Exception as e:
            logger.error(f"Failed to encode batch: {e}")
            raise EmbeddingError(f"Failed to encode batch: {e}")
    
    def encode_text(self, texts: List[str]) -> List[List[float]]:
        """
        Encode text to embeddings
        
        Args:
            texts: List of texts to encode
            
        Returns:
            List of embedding vectors
        """
        if not texts:
            return []
        
        try:
            with torch.no_grad():
                if "jina-clip" in self.config.model_name.lower():
                    inputs = self.processor(text=texts, return_tensors="pt").to(self.device)
                    text_features = self.model.get_text_features(**inputs)
                else:
                    inputs = self.processor(text=texts, return_tensors="pt").to(self.device)
                    text_features = self.model.get_text_features(**inputs)
                
                # Truncate 1024→512 when required
                if self._needs_truncation:
                    text_features = text_features[..., :self.config.embedding_dim]
                    logger.info("Truncated 1024→512 to match schema")

                # Normalize embeddings
                text_features = text_features / text_features.norm(dim=-1, keepdim=True)
                
                # Convert to CPU and list
                embeddings = text_features.cpu().float().numpy().tolist()
                
            return embeddings
            
        except Exception as e:
            logger.error(f"Failed to encode text: {e}")
            raise EmbeddingError(f"Failed to encode text: {e}")
    
    def compute_similarity(self, embedding1: List[float], embedding2: List[float]) -> float:
        """
        Compute cosine similarity between two embeddings
        
        Args:
            embedding1: First embedding vector
            embedding2: Second embedding vector
            
        Returns:
            Cosine similarity score
        """
        try:
            # Convert to numpy arrays
            emb1 = np.array(embedding1)
            emb2 = np.array(embedding2)
            
            # Compute cosine similarity
            similarity = np.dot(emb1, emb2) / (np.linalg.norm(emb1) * np.linalg.norm(emb2))
            return float(similarity)
            
        except Exception as e:
            logger.warning(f"Failed to compute similarity: {e}")
            return 0.0
    
    def search_similar_frames(
        self, 
        query_embedding: List[float], 
        frame_embeddings: List[List[float]], 
        top_k: int = 5
    ) -> List[tuple]:
        """
        Search for similar frames given a query embedding
        
        Args:
            query_embedding: Query embedding vector
            frame_embeddings: List of frame embedding vectors
            top_k: Number of top results to return
            
        Returns:
            List of (index, similarity_score) tuples
        """
        try:
            similarities = []
            
            for idx, frame_embedding in enumerate(frame_embeddings):
                if frame_embedding is None:
                    continue
                
                similarity = self.compute_similarity(query_embedding, frame_embedding)
                similarities.append((idx, similarity))
            
            # Sort by similarity score in descending order
            similarities.sort(key=lambda x: x[1], reverse=True)
            
            return similarities[:top_k]
            
        except Exception as e:
            logger.error(f"Failed to search similar frames: {e}")
            return []
    
    def is_gpu_available(self) -> bool:
        """Check if GPU is available for inference"""
        return self.device.type in ["cuda", "mps"]
    
    def get_model_info(self) -> Dict[str, Any]:
        """Get information about the loaded model"""
        info = {
            "model_name": self.config.model_name,
            "device": str(self.device),
            "device_type": self.device.type,
            "model_loaded": self.model is not None
        }
        
        if self.device.type == "cuda":
            info.update({
                "cuda_available": torch.cuda.is_available(),
                "cuda_device_count": torch.cuda.device_count(),
                "cuda_current_device": torch.cuda.current_device(),
                "cuda_device_name": torch.cuda.get_device_name() if torch.cuda.is_available() else None
            })
        
        return info
    
    def get_embedding_dimension(self) -> int:
        """Get the dimension of the embedding vectors"""
        if self.model is None:
            return 0
        
        try:
            # Test with a dummy image to get embedding dimension
            dummy_image = Image.new("RGB", (224, 224), color="white")
            dummy_embedding = self._encode_batch([dummy_image])[0]
            return len(dummy_embedding)
        except Exception as e:
            logger.warning(f"Failed to get embedding dimension: {e}")
            return 0
    
    def clear_cache(self) -> None:
        """Clear GPU cache to free memory"""
        if self.device.type == "cuda":
            torch.cuda.empty_cache()
            logger.info("🧹 [embed] Cleared CUDA cache")
    
    def __del__(self):
        """Cleanup when processor is destroyed"""
        if hasattr(self, 'model') and self.model is not None:
            del self.model
        if hasattr(self, 'processor') and self.processor is not None:
            del self.processor
        if hasattr(self, 'device') and self.device is not None and self.device.type == "cuda":
            torch.cuda.empty_cache()
