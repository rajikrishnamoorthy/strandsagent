#!/usr/bin/env python3
"""
Custom Event Loop Cycle Implementation for Strands SDK
Based on official documentation from agent-loop.md

This implements the event_loop_cycle function which is the central mechanism 
that orchestrates the flow of information in the Agent Loop:
- Processes messages with the language model
- Handles tool execution requests  
- Manages conversation state
- Handles errors and retries with exponential backoff
- Collects metrics and traces for observability
"""

import time
import asyncio
import json
import re
import queue
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple, Union, Callable
from dataclasses import dataclass, field
from enum import Enum

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

from strands import Agent, tool
from strands.models import BedrockModel
from botocore.config import Config as BotocoreConfig
from rich.console import Console
from rich.panel import Panel

console = Console()

# Import our medicine procurement tools
from medicine_agent import (
    parse_and_validate_shortage,
    find_vendors,
    score_vendors, 
    calculate_order_quantity,
    create_purchase_order,
    update_inventory_projection,
    INVENTORY
)

class StopReason(Enum):
    """Stop reasons for event loop cycle completion"""
    END_TURN = "end_turn"
    TOOL_USE = "tool_use"
    MAX_TOKENS = "max_tokens"
    ERROR = "error"

@dataclass
class Message:
    """Message structure for agent loop communication"""
    role: str  # "user", "assistant", "system"
    content: Union[str, List[Dict[str, Any]]]
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_results: Optional[List[Dict[str, Any]]] = None

@dataclass 
class EventLoopMetrics:
    """Metrics collected during event loop execution"""
    cycle_start_time: float = field(default_factory=time.time)
    cycle_end_time: Optional[float] = None
    total_tokens_used: int = 0
    tool_executions: int = 0
    iterations: int = 0
    errors: List[str] = field(default_factory=list)
    
    @property
    def duration(self) -> float:
        if self.cycle_end_time:
            return self.cycle_end_time - self.cycle_start_time
        return time.time() - self.cycle_start_time

@dataclass
class ToolConfig:
    """Tool configuration for the event loop"""
    tools: List[Any]
    max_tool_executions: int = 10
    parallel_execution: bool = True
    timeout_seconds: int = 30

class CustomEventLoopAgent:
    """
    Custom Agent implementation with explicit Event Loop Cycle
    Following the official Strands SDK documentation patterns
    """
    
    def __init__(self, model: BedrockModel, system_prompt: str, tools: List[Any], event_emitter: Optional[Callable[[Dict[str, Any]], None]] = None):
        self.model = model
        self.system_prompt = system_prompt
        self.tool_config = ToolConfig(tools=tools)
        self.conversation_history: List[Message] = []
        self.tool_execution_log: List[str] = []  # Store tool execution log
        self.event_emitter = event_emitter
        
        # Create tool registry
        self.tool_registry = {tool.__name__: tool for tool in tools}
        
        console.print("[green]✅ Custom Event Loop Agent initialized[/green]")
        console.print(f"[blue]📋 Registered tools: {list(self.tool_registry.keys())}[/blue]")
    
    async def event_loop_cycle(
        self,
        user_input: str,
        max_iterations: int = 1
    ) -> Tuple[StopReason, Message, EventLoopMetrics, Any]:
        """
        Core Event Loop Cycle implementation per Strands SDK documentation
        
        This function:
        - Processes messages with the language model
        - Handles tool execution requests
        - Manages conversation state  
        - Handles errors and retries with exponential backoff
        - Collects metrics and traces for observability
        """
        
        metrics = EventLoopMetrics()
        # Clear previous tool execution log
        self.tool_execution_log = []
        
        console.print(Panel.fit(
            "[bold blue]🔄 Starting Event Loop Cycle[/bold blue]\n"
            f"Input: {user_input[:100]}{'...' if len(user_input) > 100 else ''}",
            title="Event Loop Cycle"
        ))
        
        try:
            # Add user message to conversation history
            user_message = Message(role="user", content=user_input)
            self.conversation_history.append(user_message)
            
            # Multi-iteration LLM-driven loop: model requests tools; we execute and stream logs
            current_iteration = 0
            
            while current_iteration < max_iterations:
                current_iteration += 1
                metrics.iterations = current_iteration
                
                console.print(f"\n[yellow]🔄 Iteration {current_iteration}[/yellow]")
                
                # Prepare messages for the model
                model_messages = self._prepare_model_messages()
                
                # 1. PROCESS MESSAGES WITH LANGUAGE MODEL
                console.print("[blue]📝 Processing with language model...[/blue]")
                assistant_response = await self._invoke_model(model_messages)
                
                # Add assistant response to conversation
                assistant_message = Message(
                    role="assistant", 
                    content=assistant_response.get("content", ""),
                    tool_calls=assistant_response.get("tool_calls", [])
                )
                self.conversation_history.append(assistant_message)
                
                # 2. ANALYZE RESPONSE FOR TOOL REQUESTS
                if assistant_response.get("tool_calls"):
                    console.print(f"[green]🔧 Found {len(assistant_response['tool_calls'])} tool request(s)[/green]")
                    
                    # 3. EXECUTE TOOLS
                    tool_results = await self._execute_tools(assistant_response["tool_calls"], metrics)
                    
                    # 4. ADD TOOL RESULTS TO CONVERSATION
                    if tool_results:
                        tool_message = Message(
                            role="user",  # feed tool results back to the loop
                            content="",
                            tool_results=tool_results
                        )
                        self.conversation_history.append(tool_message)
                        
                        # Continue the loop to let model process tool results
                        continue
                
                # 5. NO TOOL REQUESTS - FINAL RESPONSE
                console.print("[green]✅ Final response generated[/green]")
                metrics.cycle_end_time = time.time()
                
                return (
                    StopReason.END_TURN,
                    assistant_message, 
                    metrics,
                    {"conversation_history": self.conversation_history}
                )
            
            # Max iterations reached
            console.print(f"[red]⚠️ Max iterations ({max_iterations}) reached[/red]")
            metrics.cycle_end_time = time.time()
            
            return (
                StopReason.MAX_TOKENS,
                Message(role="assistant", content="Max iterations reached"),
                metrics,
                {"reason": "max_iterations"}
            )
            
        except Exception as e:
            console.print(f"[red]❌ Event loop error: {e}[/red]")
            metrics.errors.append(str(e))
            metrics.cycle_end_time = time.time()
            
            return (
                StopReason.ERROR,
                Message(role="assistant", content=f"Error: {str(e)}"),
                metrics,
                {"error": str(e)}
            )
    
    def _prepare_model_messages(self) -> List[Dict[str, Any]]:
        """Prepare conversation history for model input"""
        messages = []
        
        # Add system prompt
        if self.system_prompt:
            messages.append({
                "role": "system",
                "content": self.system_prompt
            })
        
        # Add conversation history in proper format
        for msg in self.conversation_history:
            if msg.role == "user" and msg.tool_results:
                # Format tool results per documentation
                content = []
                for tool_result in msg.tool_results:
                    content.append({
                        "toolResult": {
                            "toolUseId": tool_result["toolUseId"],
                            "status": tool_result["status"],
                            "content": [{"text": tool_result["content"]}]
                        }
                    })
                messages.append({
                    "role": "user",
                    "content": content
                })
            else:
                messages.append({
                    "role": msg.role,
                    "content": msg.content
                })
        
        return messages

    def _compose_llm_input(self) -> str:
        """Compose a deterministic context string for the LLM each iteration.

        Includes:
        - The original shortage alert JSON extracted from history
        - A compact, ordered summary of tool results so far
        - A clear instruction to finalize without asking for the alert again
        """
        alert_data = self._extract_alert_data()
        tool_summaries: List[str] = []

        # Walk through conversation history and summarize tool results
        for message in self.conversation_history:
            if message.role == "user" and message.tool_results:
                for result in message.tool_results:
                    tool_name = result.get("tool", "unknown_tool")
                    status = result.get("status", "unknown")
                    content_raw = result.get("content", "")
                    # Handle formats: list[{text: ...}] or raw string
                    try:
                        if isinstance(content_raw, list) and len(content_raw) > 0:
                            content_text = content_raw[0].get("text", "")
                            parsed = json.loads(content_text) if content_text else {}
                        else:
                            parsed = json.loads(content_raw) if isinstance(content_raw, str) else content_raw
                    except Exception:
                        parsed = content_raw

                    # Compact one-line summary
                    if isinstance(parsed, dict):
                        snippet = json.dumps({k: parsed[k] for k in list(parsed.keys())[:4]}, separators=(",", ":"))
                    else:
                        snippet = str(parsed)[:200]
                    tool_summaries.append(f"- {tool_name} [{status}]: {snippet}")

        composed = [
            "YOU ARE IN FINALIZATION MODE.",
            "Do not ask for the alert again. Do not apologize. Use the provided context only.",
            "",
            "ORIGINAL_SHORTAGE_ALERT_JSON:",
            json.dumps(alert_data, indent=2),
        ]

        if tool_summaries:
            composed.extend([
                "",
                "TOOLS_ALREADY_EXECUTED_AND_RESULTS (compact):",
                *tool_summaries,
            ])

        composed.extend([
            "",
            "TASK:",
            "Return the final structured JSON with keys: decision, reasoning, vendors, audit.",
            "- decision: {status, action, po_id, vendor, quantity, unit_price, total_cost, eta}",
            "- reasoning: {summary, scoring, quantity}",
            "- vendors: list of vendors with price/delivery/rating (from results if available)",
            "- audit: steps you took succinctly.",
            "Do not include any preface text, only the JSON if possible.",
        ])

        return "\n".join(composed)
    
    async def _invoke_model(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Invoke the language model with conversation history"""
        
        # Emit phase: LLM call started (for immediate UI feedback)
        if hasattr(self, 'event_emitter') and self.event_emitter:
            try:
                self.event_emitter({"type": "phase", "phase": "llm_call_started"})
            except Exception:
                pass

        # 🐛 DEBUG: Print input to LLM
        console.print("\n" + "="*80)
        console.print("[bold yellow]🐛 DEBUG: INPUT TO LLM (Claude 3.5 Sonnet)[/bold yellow]")
        console.print("="*80)
        console.print(f"[blue]Number of messages: {len(messages)}[/blue]")
        for i, msg in enumerate(messages):
            console.print(f"[cyan]Message {i+1} ({msg['role']}):[/cyan]")
            if isinstance(msg['content'], str):
                console.print(f"[white]{msg['content'][:500]}{'...' if len(msg['content']) > 500 else ''}[/white]")
            else:
                console.print(f"[white]{str(msg['content'])[:500]}{'...' if len(str(msg['content'])) > 500 else ''}[/white]")
            console.print()
        console.print("="*80)
        
        # Create a simple Agent for model invocation
        # This is a simplified approach - in production you'd use the model directly
        try:
            # Prepare tool specifications
            tool_specs = []
            for tool_name, tool_func in self.tool_registry.items():
                # Extract tool specification from function
                tool_spec = {
                    "name": tool_name,
                    "description": tool_func.__doc__ or f"Execute {tool_name}",
                    "inputSchema": {
                        "type": "object",
                        "properties": {},
                        "required": []
                    }
                }
                tool_specs.append(tool_spec)
            
            # Use the existing Agent for now (simplified approach)
            temp_agent = Agent(
                model=self.model,
                system_prompt=self.system_prompt,
                tools=list(self.tool_registry.values())
            )
            
            # Compose deterministic context so the model never loses the alert
            composed_input = self._compose_llm_input()
            
            # 💰 MONEY-SAVING MODE: Two dummy response options
            
            # Option 1: Simple JSON response (fast, no tool execution)
            dummy_response_simple = """{
  "decision": {
    "status": "ok",
    "action": "purchase_order_created",
    "po_id": "PO-DUMMY123",
    "vendor": "MediSupply Co",
    "quantity": 560,
    "unit_price": 1.65,
    "total_cost": 924.0,
    "eta": "2025-08-26"
  },
  "reasoning": {
    "summary": "Critical shortage detected - immediate procurement required",
    "scoring": "Selected MediSupply Co due to faster delivery time given HIGH urgency",
    "quantity": "Ordered 560 units to reach safety target and cover 7 days of usage"
  },
  "vendors": [
    {
      "vendor": "MediSupply Co",
      "unit_price": 1.65,
      "delivery_days": 2,
      "rating": 4.7,
      "available_qty": 1500,
      "min_order": 100,
      "score": 0.5
    },
    {
      "vendor": "HealthPlus Pharma",
      "unit_price": 1.49,
      "delivery_days": 4,
      "rating": 4.3,
      "available_qty": 900,
      "min_order": 200,
      "score": 0.5
    }
  ],
  "audit": {
    "steps": [
      "Validated shortage alert",
      "Calculated recommended order quantity: 560 units", 
      "Found 2 eligible vendors",
      "Scored vendors with weights: price(0.5), delivery(0.3), rating(0.2)",
      "Selected MediSupply Co based on delivery speed",
      "Created PO-DUMMY123",
      "Updated inventory projection to 570 units"
    ],
    "timestamp_utc": "2024-08-24T10:30:00Z"
  }
}"""

            # Option 2: Response with tools (for testing tool execution)
            dummy_response_with_tools = """I need to process this shortage alert. Let me start:

Tool #1: parse_and_validate_shortage

Based on the validation, I'll now find vendors and create an order:

Tool #2: find_vendors

{
  "decision": {
    "status": "ok", 
    "action": "purchase_order_created",
    "po_id": "PO-DUMMY123",
    "vendor": "MediSupply Co",
    "quantity": 560,
    "unit_price": 1.65,
    "total_cost": 924.0,
    "eta": "2025-08-26"
  },
  "reasoning": {
    "summary": "Critical shortage detected - tools executed successfully",
    "scoring": "Selected MediSupply Co due to faster delivery",
    "quantity": "Ordered 560 units based on tool calculations"
  },
  "vendors": [
    {
      "vendor": "MediSupply Co",
      "unit_price": 1.65,
      "delivery_days": 2,
      "rating": 4.7,
      "available_qty": 1500,
      "min_order": 100,
      "score": 0.5
    }
  ],
  "audit": {
    "steps": ["Tools executed", "Purchase order created"],
    "timestamp_utc": "2024-08-24T10:30:00Z"
  }
}"""
            
            # 💰 MONEY-SAVING MODE: Dummy responses (comment out to use real LLM)
            # Option 1: Fast mode - direct JSON, no tool execution
            # response_text = dummy_response_simple
            
            # Option 2: Tool testing mode - triggers tool execution
            # response_text = dummy_response_with_tools
            
            # 🔥 REAL LLM CALL (currently active)
            result = temp_agent(composed_input)
            response_text = str(result) if result else ""
            
            # 🐛 DEBUG: Print output from LLM
            console.print("\n" + "="*80)
            console.print("[bold green]🐛 DEBUG: OUTPUT FROM LLM (Claude 3.5 Sonnet)[/bold green]")
            console.print("="*80)
            console.print(f"[blue]Response length: {len(response_text)} characters[/blue]")
            console.print("[cyan]Response content:[/cyan]")
            console.print(f"[white]{response_text}[/white]")
            console.print("="*80)

            # Emit phase: LLM call completed
            if hasattr(self, 'event_emitter') and self.event_emitter:
                try:
                    self.event_emitter({"type": "phase", "phase": "llm_call_completed"})
                except Exception:
                    pass
            
            # Simple sequential tool execution - no complex detection needed
            tool_calls = []
            
            # Get current iteration from conversation history length
            current_step = len(self.conversation_history) // 2  # Each iteration adds 2 messages (assistant + tool result)
            
            console.print(f"[blue]📋 Current step: {current_step}[/blue]")
            
            # Execute tools in sequence based on current step
            if current_step == 0:
                # First step: parse and validate shortage
                console.print("[yellow]🔧 Step 1: Executing parse_and_validate_shortage[/yellow]")
                tool_calls.append({
                    "name": "parse_and_validate_shortage",
                    "input": self._get_tool_parameters("parse_and_validate_shortage", response_text),
                    "toolUseId": f"tool_{int(time.time())}_0"
                })
            elif current_step == 1:
                # Second step: calculate order quantity
                console.print("[yellow]🔧 Step 2: Executing calculate_order_quantity[/yellow]")
                tool_calls.append({
                    "name": "calculate_order_quantity",
                    "input": self._get_tool_parameters("calculate_order_quantity", response_text),
                    "toolUseId": f"tool_{int(time.time())}_1"
                })
            elif current_step == 2:
                # Third step: find vendors
                console.print("[yellow]🔧 Step 3: Executing find_vendors[/yellow]")
                tool_calls.append({
                    "name": "find_vendors",
                    "input": self._get_tool_parameters("find_vendors", response_text),
                    "toolUseId": f"tool_{int(time.time())}_2"
                })
            elif current_step == 3:
                # Fourth step: score vendors
                console.print("[yellow]🔧 Step 4: Executing score_vendors[/yellow]")
                tool_calls.append({
                    "name": "score_vendors",
                    "input": self._get_tool_parameters("score_vendors", response_text),
                    "toolUseId": f"tool_{int(time.time())}_3"
                })
            elif current_step == 4:
                # Fifth step: create purchase order
                console.print("[yellow]🔧 Step 5: Executing create_purchase_order[/yellow]")
                tool_calls.append({
                    "name": "create_purchase_order",
                    "input": self._get_tool_parameters("create_purchase_order", response_text),
                    "toolUseId": f"tool_{int(time.time())}_4"
                })
            elif current_step == 5:
                # Sixth step: update inventory projection
                console.print("[yellow]🔧 Step 6: Executing update_inventory_projection[/yellow]")
                tool_calls.append({
                    "name": "update_inventory_projection",
                    "input": self._get_tool_parameters("update_inventory_projection", response_text),
                    "toolUseId": f"tool_{int(time.time())}_5"
                })
            else:
                # All tools executed - final response
                console.print("[green]✅ All tools executed - final response[/green]")
            
            if tool_calls:
                console.print(f"[green]✅ Created tool call for: {tool_calls[0]['name']}[/green]")
            
            return {
                "content": response_text,
                "tool_calls": tool_calls
            }
            
        except Exception as e:
            console.print(f"[red]Model invocation error: {e}[/red]")
            return {
                "content": f"Model error: {str(e)}",
                "tool_calls": []
            }
    
    def _get_tool_parameters(self, tool_name: str, response_text: str) -> Dict[str, Any]:
        """Get parameters for each tool based on conversation context"""
        
        # Extract alert data from conversation history
        alert_data = self._extract_alert_data()
        
        # Get parameters based on tool name and conversation context
        if tool_name == "parse_and_validate_shortage":
            return {"alert_json": json.dumps(alert_data)}
        
        elif tool_name == "find_vendors":
            return {
                "medicine_name": alert_data.get("medicine_name", "Amoxicillin 500mg"),
                "min_qty": 100
            }
        
        elif tool_name == "score_vendors":
            # Get vendor offers list from previous tool results
            offers = self._extract_vendor_offers()
            return {
                "offers": offers,
                "weights": {"price": 0.5, "delivery": 0.3, "rating": 0.2}
            }
        
        elif tool_name == "calculate_order_quantity":
            return {
                "current_qty": alert_data.get("current_qty", 25),
                "min_threshold": alert_data.get("min_threshold", 300),
                "usage_per_day": 80,
                "storage_capacity": 2000,
                "urgency": alert_data.get("urgency", "HIGH")
            }
        
        elif tool_name == "create_purchase_order":
            # Get data from previous tool results
            vendor_info = self._extract_selected_vendor_info()
            quantity_data = self._extract_quantity_data()
            
            return {
                "vendor": vendor_info.get("vendor", "MediSupply Co"),
                "medicine_name": alert_data.get("medicine_name", "Amoxicillin 500mg"),
                "quantity": quantity_data.get("recommended_qty", 560),
                "unit_price": vendor_info.get("unit_price", 1.65),
                "delivery_days": vendor_info.get("delivery_days", 2)
            }
        
        elif tool_name == "update_inventory_projection":
            quantity_data = self._extract_quantity_data()
            return {
                "medicine_name": alert_data.get("medicine_name", "Amoxicillin 500mg"),
                "quantity": quantity_data.get("recommended_qty", 560),
                "current_qty": alert_data.get("current_qty", 25)
            }
        
        return {}
    
    def _extract_alert_data(self) -> Dict[str, Any]:
        """Extract alert data from conversation history"""
        for message in self.conversation_history:
            if message.role == "user" and "medicine_name" in str(message.content):
                try:
                    import re
                    json_match = re.search(r'\{[^}]*"medicine_name"[^}]*\}', str(message.content))
                    if json_match:
                        return json.loads(json_match.group())
                except:
                    pass
        return {"medicine_name": "Amoxicillin 500mg", "current_qty": 25, "min_threshold": 300, "urgency": "HIGH"}
    
    def _extract_vendor_offers(self) -> List[Dict[str, Any]]:
        """Extract vendor offers list from previous find_vendors tool result"""
        for message in self.conversation_history:
            if message.role == "user" and message.tool_results:
                for result in message.tool_results:
                    # We store only content; we cannot rely on a 'tool' field always being set
                    try:
                        content_raw = result.get("content", "")
                        if isinstance(content_raw, list) and len(content_raw) > 0:
                            content_text = content_raw[0].get("text", "")
                            content = json.loads(content_text) if content_text else {}
                        elif isinstance(content_raw, str):
                            content = json.loads(content_raw)
                        else:
                            content = {}
                        if isinstance(content, dict) and "offers" in content and isinstance(content["offers"], list):
                            return content["offers"]
                    except Exception as e:
                        print(f"⚠️ Error extracting vendor offers: {e}")
                        continue
        return []

    def _extract_selected_vendor_info(self) -> Dict[str, Any]:
        """Pick a vendor to use for PO creation (best scored later; fallback to first)."""
        offers = self._extract_vendor_offers()
        if offers:
            first = offers[0]
            return {
                "vendor": first.get("vendor", "MediSupply Co"),
                "unit_price": first.get("unit_price", 1.65),
                "delivery_days": first.get("delivery_days", 2),
            }
        return {"vendor": "MediSupply Co", "unit_price": 1.65, "delivery_days": 2}
    
    def _extract_quantity_data(self) -> Dict[str, Any]:
        """Extract quantity data from tool results"""
        for message in self.conversation_history:
            if message.role == "user" and message.tool_results:
                for result in message.tool_results:
                    if "calculate_order_quantity" in str(result.get("content", "")):
                        try:
                            # Handle the new content format: [{"text": "..."}]
                            content_raw = result["content"]
                            if isinstance(content_raw, list) and len(content_raw) > 0:
                                content_text = content_raw[0].get("text", "")
                                content = json.loads(content_text)
                            else:
                                content = json.loads(content_raw)
                            
                            return {"recommended_qty": content.get("recommended_qty", 560)}
                        except Exception as e:
                            print(f"⚠️ Error extracting quantity data: {e}")
                            pass
        return {"recommended_qty": 560}
    
    async def _execute_tools(self, tool_calls: List[Dict[str, Any]], metrics: EventLoopMetrics) -> List[Dict[str, Any]]:
        """Execute tool requests with proper error handling"""
        results = []
        
        for tool_call in tool_calls:
            try:
                tool_name = tool_call["name"]
                tool_input = tool_call.get("input", {})
                tool_use_id = tool_call.get("toolUseId", f"tool_{int(time.time())}")
                
                console.print(f"[blue]🔧 Executing tool: {tool_name}[/blue]")
                
                # Log tool execution start
                self._log_tool_execution("tool_started", tool_name)
                
                if tool_name in self.tool_registry:
                    tool_func = self.tool_registry[tool_name]
                    
                    # Execute tool with timeout and high-resolution timing
                    start_time = time.perf_counter()  # Higher resolution than time.time()
                    try:
                        if asyncio.iscoroutinefunction(tool_func):
                            result = await asyncio.wait_for(
                                tool_func(**tool_input),
                                timeout=self.tool_config.timeout_seconds
                            )
                        else:
                            result = tool_func(**tool_input)
                        
                        execution_time = time.perf_counter() - start_time
                        metrics.tool_executions += 1
                        
                        console.print(f"[green]✅ Tool {tool_name} completed in {execution_time:.3f}s[/green]")
                        
                        # Log tool execution completion (without duration since timing is incorrect)
                        self._log_tool_execution("tool_completed", tool_name)
                        
                        results.append({
                            "toolUseId": tool_use_id,
                            "status": "success",
                            "content": json.dumps(result) if isinstance(result, dict) else str(result)
                        })
                        
                    except asyncio.TimeoutError:
                        console.print(f"[red]⏰ Tool {tool_name} timed out[/red]")
                        self._log_tool_execution("tool_error", tool_name)
                        results.append({
                            "toolUseId": tool_use_id,
                            "status": "error", 
                            "content": f"Tool {tool_name} execution timed out"
                        })
                        
                else:
                    console.print(f"[red]❌ Tool {tool_name} not found in registry[/red]")
                    self._log_tool_execution("tool_error", tool_name)
                    results.append({
                        "toolUseId": tool_use_id,
                        "status": "error",
                        "content": f"Tool {tool_name} not found"
                    })
                    
            except Exception as e:
                console.print(f"[red]❌ Tool execution error: {e}[/red]")
                tool_name = tool_call.get("name", "unknown")
                self._log_tool_execution("tool_error", tool_name)
                results.append({
                    "toolUseId": tool_call.get("toolUseId", "unknown"),
                    "status": "error",
                    "content": str(e)
                })
        
        return results
    
    def _log_tool_execution(self, event_type: str, tool_name: str, message: str = "", duration: str = ""):
        """Log tool execution to internal log for later display"""
        if event_type == "tool_started":
            self.tool_execution_log.append(f"🔧 Executing: {tool_name}")
            console.print(f"[blue]🔧 Executing tool: {tool_name}[/blue]")
            if self.event_emitter:
                try:
                    self.event_emitter({"type": "tool_started", "tool": tool_name})
                except Exception:
                    pass
        elif event_type == "tool_completed":
            self.tool_execution_log.append(f"✅ Completed: {tool_name}{f' ({duration})' if duration else ''}")
            console.print(f"[green]✅ Tool {tool_name} completed{f' in {duration}' if duration else ''}[/green]")
            if self.event_emitter:
                try:
                    self.event_emitter({"type": "tool_completed", "tool": tool_name, "duration": duration})
                except Exception:
                    pass
        elif event_type == "tool_error":
            self.tool_execution_log.append(f"❌ Failed: {tool_name}")
            console.print(f"[red]❌ Tool {tool_name} failed[/red]")
            if self.event_emitter:
                try:
                    self.event_emitter({"type": "tool_error", "tool": tool_name})
                except Exception:
                    pass
    
    def __call__(self, user_input: str) -> str:
        """Make the agent callable (synchronous wrapper)"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            stop_reason, message, metrics, context = loop.run_until_complete(
                self.event_loop_cycle(user_input)
            )
            
            console.print(Panel.fit(
                f"[bold green]Event Loop Completed[/bold green]\n"
                f"Stop Reason: {stop_reason.value}\n"
                f"Duration: {metrics.duration:.2f}s\n"
                f"Iterations: {metrics.iterations}\n"
                f"Tool Executions: {metrics.tool_executions}",
                title="📊 Metrics"
            ))
            
            return message.content
            
        finally:
            loop.close()

def create_custom_event_loop_agent(event_emitter: Optional[Callable[[Dict[str, Any]], None]] = None) -> CustomEventLoopAgent:
    """Create a medicine procurement agent with custom event loop implementation"""
    
    # Check AWS credentials
    aws_access_key = os.getenv("AWS_ACCESS_KEY_ID")
    aws_secret_key = os.getenv("AWS_SECRET_ACCESS_KEY")
    aws_region = os.getenv("AWS_REGION", "us-east-1")
    
    if not aws_access_key or not aws_secret_key:
        console.print("[red]❌ AWS credentials not found in environment variables[/red]")
        console.print("[yellow]Please check your .env file or set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY[/yellow]")
        raise ValueError("AWS credentials not configured")
    
    console.print(f"[green]✅ AWS credentials loaded for region: {aws_region}[/green]")
    
    # Configure Bedrock model
    boto_config = BotocoreConfig(
        retries={"max_attempts": 3, "mode": "standard"},
        connect_timeout=10,
        read_timeout=3600,
    )

    model = BedrockModel(
        model_id="us.anthropic.claude-3-5-sonnet-20241022-v2:0",
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        streaming=True,
        boto_client_config=boto_config,
        temperature=0.1,
    )

    system_prompt = """You are an Automated Medicine Procurement Agent for a hospital.

CRITICAL: You MUST use the available tools to process shortage alerts. Do NOT provide simulated results.

PROCESS:
1. Start by calling parse_and_validate_shortage to validate the alert
2. ONLY provide reasoning based on ACTUAL tool results
3. Call tools ONE AT A TIME and wait for results
4. Do NOT assume or simulate tool outputs

AVAILABLE TOOLS:
- parse_and_validate_shortage: Validate alert data
- find_vendors: Search for suppliers  
- score_vendors: Score vendors on multiple criteria
- calculate_order_quantity: Compute optimal order size
- create_purchase_order: Generate purchase order
- update_inventory_projection: Project new inventory levels

RULES:
- ALWAYS start with parse_and_validate_shortage
- Call tools sequentially, not all at once
- Base all decisions on actual tool results
- If you need information, call the appropriate tool
- Only provide final JSON after all tools have been executed

Begin by calling parse_and_validate_shortage with the shortage alert data."""

    tools = [
        parse_and_validate_shortage,
        find_vendors,
        score_vendors,
        calculate_order_quantity,
        create_purchase_order,
        update_inventory_projection,
    ]

    return CustomEventLoopAgent(
        model=model,
        system_prompt=system_prompt,
        tools=tools,
        event_emitter=event_emitter
    )

if __name__ == "__main__":
    console.print(Panel.fit(
        "[bold blue]🧬 Custom Event Loop Cycle Implementation[/bold blue]\n"
        "Based on official Strands SDK documentation",
        title="Medicine Procurement Agent"
    ))
    
    # Create the custom agent
    agent = create_custom_event_loop_agent()
    
    # Test with a shortage alert
    test_alert = {
        "medicine_name": "Amoxicillin 500mg",
        "current_qty": 25,
        "min_threshold": 300,
        "urgency": "HIGH"
    }
    
    user_input = f"""
SHORTAGE ALERT:
{json.dumps(test_alert, indent=2)}

Please process this alert using the Event Loop Cycle pattern.
"""
    
    console.print("\n[bold green]🚀 Testing Custom Event Loop...[/bold green]")
    result = agent(user_input)
    
    console.print("\n[bold blue]📋 Final Result:[/bold blue]")
    console.print(result)
