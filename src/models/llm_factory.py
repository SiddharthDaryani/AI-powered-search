import torch
from transformers import (
    AutoTokenizer, 
    AutoModelForCausalLM, 
    BitsAndBytesConfig,
    DynamicCache
)
from typing import Optional, Dict
import os
import copy
from src.utils.config import settings

class HybridLLM:
    _instance = None
    _model = None
    _tokenizer = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(HybridLLM, cls).__new__(cls)
        return cls._instance

    def __init__(self, model_name: str = None):
        if self._model is not None:
            return
            
        model_name = model_name or settings.llm_model
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16
        )
        
        print(f"Loading LLM: {model_name} on {self.device}...")
        self._tokenizer = AutoTokenizer.from_pretrained(
            model_name, 
            token=settings.hf_token
        )
        self._tokenizer.pad_token = self._tokenizer.eos_token
        
        self._model = AutoModelForCausalLM.from_pretrained(
            model_name,
            quantization_config=bnb_config,
            device_map="auto",
            torch_dtype=torch.bfloat16,
            trust_remote_code=True,
            token=settings.hf_token
        )
            
        self.kv_cache = None
        print("LLM Loaded successfully.")

    @property
    def model(self):
        return self._model

    @property
    def tokenizer(self):
        return self._tokenizer
        
    def preload_cache(self, knowledge_prompt: str):
        """Precompute KV cache for CAG"""
        # Ensure we start fresh
        inputs = self.tokenizer(knowledge_prompt, return_tensors="pt").to(self.device)
        
        self.kv_cache = DynamicCache()
        with torch.no_grad():
            outputs = self.model(
                input_ids=inputs.input_ids,
                attention_mask=inputs.attention_mask,
                past_key_values=self.kv_cache,
                use_cache=True
            )
        print(f"KV Cache built for {inputs.input_ids.shape[1]} tokens.")
    
    def generate_with_cache(self, query: str, max_tokens: int = 512):
        """Generate using CAG with the pre-built KV cache"""
        if self.kv_cache is None:
            # Standard RAG prompt (no prefix cache)
            prompt = f"<|begin_of_text|><|start_header_id|>user<|end_header_id|>\n\n{query}<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n"
            inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
            current_cache = None
            current_mask = inputs.attention_mask
        else:
            # CAG prompt (appended to prefix cache)
            # Note: We do NOT add <|begin_of_text|> here because it's in the cache
            prompt = f"<|start_header_id|>user<|end_header_id|>\n\nUsing the knowledge provided, answer: {query}<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n"
            inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
            
            # To avoid modifying the global static cache, we create a copy for this generation
            current_cache = copy.deepcopy(self.kv_cache)

            # Create a combined attention mask: [ones for cache] + [mask for new input]            cache_len = self.kv_cache.get_seq_length()
            new_len = inputs.input_ids.shape[1]
            
            # Combined mask must be (batch_size, cache_len + new_len)
            cache_mask = torch.ones((1, cache_len), dtype=torch.long, device=self.device)
            current_mask = torch.cat([cache_mask, inputs.attention_mask], dim=1)

        with torch.no_grad():
            outputs = self.model.generate(
                input_ids=inputs.input_ids,
                attention_mask=current_mask,
                past_key_values=current_cache,
                max_new_tokens=max_tokens,
                temperature=0.7,
                do_sample=True,
                pad_token_id=self.tokenizer.eos_token_id,
                eos_token_id=self.tokenizer.eos_token_id
            )
        
        # We only want the newly generated tokens
        return self.tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
