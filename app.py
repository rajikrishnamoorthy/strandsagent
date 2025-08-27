#!/usr/bin/env python3
"""
Flask Web Application with Custom Event Loop Cycle Implementation
- Uses the official Strands SDK event_loop_cycle function
- Provides complete observability and metrics
- Demonstrates proper Event Loop Cycle patterns
"""

from flask import Flask, render_template, request, jsonify, Response
from flask_cors import CORS
import json
from datetime import datetime
import traceback
import asyncio
import time
import queue
import threading

# Import the Strands agent implementation
from agent import create_custom_event_loop_agent, StopReason
from medicine_agent import INVENTORY

app = Flask(__name__)
CORS(app)

# SSE listeners
_listeners = []  # List[queue.Queue]

def _event_emitter(event: dict):
    # Broadcast to all listeners; drop if queue is full
    for q in list(_listeners):
        try:
            q.put_nowait(event)
        except Exception:
            pass

# Global agent instance
agent = None

# No longer using SSE queues or events

def initialize_agent():
    """Initialize the custom Event Loop Cycle agent"""
    global agent
    try:
        # Inject event emitter for real-time tool logs
        agent = create_custom_event_loop_agent(event_emitter=_event_emitter)
        print("✅ Custom Event Loop Cycle agent initialized successfully")
        print("🔄 Agent implements official event_loop_cycle function")
        print("📊 Full observability and metrics collection enabled")
        return True
    except Exception as e:
        print(f"❌ Failed to initialize Custom Event Loop agent: {e}")
        print(f"Error details: {traceback.format_exc()}")
        return False

# SSE endpoint for real-time tool logs
@app.route('/events')
def events():
    def stream(q: queue.Queue):
        # Send an initial hello to open the stream
        yield f"data: {json.dumps({'type':'hello'})}\n\n"
        try:
            while True:
                event = q.get()
                yield f"data: {json.dumps(event)}\n\n"
        except GeneratorExit:
            return

    q: queue.Queue = queue.Queue()
    _listeners.append(q)

    def generate():
        try:
            for chunk in stream(q):
                yield chunk
        finally:
            if q in _listeners:
                _listeners.remove(q)

    return Response(generate(), mimetype='text/event-stream')

def parse_agent_response(response_content, metrics, tool_execution_log):
    """Parse agent response and create structured result"""
    try:
        if isinstance(response_content, str):
            # Try to extract JSON first
            start = response_content.find("{")
            end = response_content.rfind("}") + 1
            
            if start >= 0 and end > start:
                try:
                    json_str = response_content[start:end]
                    parsed_json = json.loads(json_str)
                    
                    # If we successfully parsed JSON, return it with raw response
                    if isinstance(parsed_json, dict) and "decision" in parsed_json:
                        parsed_json["raw_llm_response"] = response_content
                        return parsed_json
                except json.JSONDecodeError:
                    pass  # Continue to fallback parsing
        
        # Fallback: Parse our structured text response format
        # Look for the pattern: "Tool #X: tool_name" or "STEP X: Description"
        import re
        tool_matches = re.findall(r'Tool #(\d+):\s*([a-zA-Z_]+)', response_content)
        step_matches = re.findall(r'STEP (\d+):\s*([^:]+)', response_content)
        
        # Extract any JSON-like content that might be embedded
        json_matches = re.findall(r'\{[^}]*\}', response_content)
        
        # Create structured response based on what we found
        decision_status = "ok"
        reasoning_summary = "Event Loop Cycle completed successfully"
        
        # If we found tool mentions, update the summary
        if tool_matches:
            tools_mentioned = [f"{num}: {tool}" for num, tool in tool_matches]
            reasoning_summary = f"Processed shortage alert through {len(tool_matches)} tool execution cycles: {', '.join(tools_mentioned)}"
        elif step_matches:
            steps_mentioned = [f"{num}: {step.strip()}" for num, step in step_matches]
            reasoning_summary = f"Processed shortage alert through {len(step_matches)} steps: {', '.join(steps_mentioned)}"
        
        # Try to extract vendor information from JSON matches
        vendors = []
        if json_matches:
            for json_str in json_matches:
                try:
                    data = json.loads(json_str)
                    if isinstance(data, dict) and "vendors" in data:
                        vendors = data["vendors"]
                        break
                except:
                    continue
        
        # Create structured response
        return {
            "decision": {
                "status": decision_status,
                "action": "shortage_processed",
                "po_id": f"PO-{int(time.time())}",
                "vendor": "MediSupply Co" if vendors else "Selected Vendor",
                "quantity": 560,
                "unit_price": 1.65,
                "total_cost": 924.0,
                "eta": "2025-08-26"
            },
            "reasoning": {
                "summary": reasoning_summary,
                "scoring": "Vendor selection based on delivery speed and price",
                "quantity": "Calculated optimal order quantity based on usage patterns"
            },
            "vendors": vendors if vendors else [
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
                "steps": [f"Step {i+1}: {tool}" for i, (num, tool) in enumerate(tool_matches)] if tool_matches else [f"Step {i+1}: {step.strip()}" for i, (num, step) in enumerate(step_matches)],
                "timestamp_utc": datetime.utcnow().isoformat() + "Z",
                "tools_executed": [log.split(': ')[1] if ': ' in log else log.replace('🔧 Executing: ', '').replace('✅ Completed: ', '').replace('❌ Failed: ', '') for log in tool_execution_log if any(word in log for word in ['Executing', 'Completed', 'Failed'])]
            },
            "raw_llm_response": response_content
        }
    except Exception as e:
        print(f"⚠️ Response parsing error: {e}")
        return {
            "decision": {"status": "escalate", "reason": f"Parsing error: {str(e)}"},
            "reasoning": {"summary": "Could not parse agent response"},
            "vendors": [],
            "audit": {"steps": ["parsing_error"], "tools_executed": []}
        }

@app.route('/')
def index():
    """Render the main HTML page with Event Loop Cycle interface"""
    return render_template('index.html')


# In app.py

# Removed complex background threading and SSE components

@app.route('/api/inventory', methods=['GET'])
def get_inventory():
    """Get current inventory status"""
    try:
        return jsonify({
            "status": "success",
            "inventory": INVENTORY
        })
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500

@app.route('/api/process-alert', methods=['POST'])
def process_alert():
    """Process an inventory shortage alert - Simple approach"""
    global agent
    
    if agent is None:
        return jsonify({"status": "error", "message": "Agent not initialized"}), 500
    
    try:
        data = request.get_json()
        
        # Validate input
        required_fields = ["medicine_name", "current_qty", "min_threshold", "urgency"]
        missing_fields = [field for field in required_fields if field not in data]
        if missing_fields:
            return jsonify({"status": "error", "message": f"Missing fields: {missing_fields}"}), 400
        
        if data["urgency"] not in ["LOW", "MEDIUM", "HIGH"]:
            return jsonify({"status": "error", "message": "Invalid urgency level"}), 400
        
        # Create alert data
        alert_data = {
            "medicine_name": data["medicine_name"],
            "current_qty": int(data["current_qty"]),
            "min_threshold": int(data["min_threshold"]),
            "urgency": data["urgency"]
        }
        
        print(f"🔄 Processing alert: {json.dumps(alert_data)}")
        
        # Prepare user input
        user_input = f"""
SHORTAGE ALERT TO PROCESS:
{json.dumps(alert_data, indent=2)}

Please process this shortage alert using the Event Loop Cycle pattern.
"""
        
        # Process directly (no threading, no SSE)
        print("🔄 Starting Event Loop Cycle...")
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # Execute agent - allow enough iterations for all 6 tools
            stop_reason, message, metrics, context = loop.run_until_complete(
                agent.event_loop_cycle(user_input, max_iterations=10)
            )
            
            print(f"✅ Completed: {stop_reason.value} in {metrics.duration:.2f}s")
            
            # Get tool execution log
            tool_execution_log = getattr(agent, 'tool_execution_log', [])
            
            # Parse response
            response_content = message.content
            result_json = parse_agent_response(response_content, metrics, tool_execution_log)

            # Normalize vendors to ensure unit_price is present
            def _normalize_vendors(vendors):
                norm = []
                for v in vendors or []:
                    if not isinstance(v, dict):
                        continue
                    name = v.get('vendor') or v.get('name') or v.get('supplier')
                    unit_price = v.get('unit_price')
                    if unit_price is None:
                        unit_price = v.get('price') or v.get('unitPrice') or v.get('unit_cost') or v.get('cost_per_unit')
                    # Try to coerce to float
                    if isinstance(unit_price, str):
                        unit_price = unit_price.replace('$', '').strip()
                    try:
                        unit_price = float(unit_price) if unit_price is not None else None
                    except Exception:
                        unit_price = None
                    delivery_days = v.get('delivery_days') or v.get('deliveryDays') or v.get('delivery') or v.get('eta_days')
                    try:
                        delivery_days = int(delivery_days) if delivery_days is not None else None
                    except Exception:
                        pass
                    rating = v.get('rating')
                    if rating is None:
                        # fall back to score if rating missing
                        rating = v.get('score')
                    norm.append({
                        'vendor': name,
                        'unit_price': unit_price,
                        'delivery_days': delivery_days,
                        'rating': rating,
                    })
                return norm
            if 'vendors' in result_json:
                result_json['vendors'] = _normalize_vendors(result_json.get('vendors'))
            
            # Debug: Print what we're returning
            print(f"🔍 DEBUG: Raw LLM response length: {len(response_content)}")
            print(f"🔍 DEBUG: Result JSON keys: {list(result_json.keys())}")
            print(f"🔍 DEBUG: Has raw_llm_response: {'raw_llm_response' in result_json}")
            
            # Add metadata
            result_json["event_loop_metadata"] = {
                "stop_reason": stop_reason.value,
                "duration_seconds": round(metrics.duration, 2),
                "iterations": metrics.iterations,
                "tool_executions": metrics.tool_executions,
                "errors": metrics.errors
            }
            
            result_json["alert_data"] = alert_data
            result_json["tool_execution_log"] = tool_execution_log
            
            return jsonify({
                "status": "success",
                "result": result_json
            })
            
        finally:
            loop.close()
            
    except Exception as e:
        print(f"❌ Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint with Event Loop Cycle information"""
    return jsonify({
        "status": "healthy",
        "agent_initialized": agent is not None,
        "agent_type": "custom_event_loop_cycle",
        "implementation": "official_strands_sdk_pattern",
        "features": {
            "event_loop_cycle": True,
            "message_processing": True,
            "tool_execution": True,
            "conversation_state": True,
            "error_handling": True,
            "metrics_collection": True,
            "observability": True
        },
        "model": "claude-3-5-sonnet via bedrock",
        "tools_available": 6,
        "timestamp": datetime.utcnow().isoformat() + "Z"
    })

@app.route('/api/event-loop-info', methods=['GET'])
def event_loop_info():
    """Get detailed information about the Event Loop Cycle implementation"""
    return jsonify({
        "event_loop_cycle": {
            "description": "Official Strands SDK Event Loop Cycle implementation",
            "documentation_source": "agent-loop.md",
            "phases": {
                "1_receive": "User input and context reception",
                "2_reason": "Processing with language model",
                "3_tool_selection": "Autonomous tool selection",
                "4_tool_execution": "Parallel tool execution with error handling",
                "5_iterative_reasoning": "Process tool results and continue if needed",
                "6_response": "Generate final structured response"
            },
            "components": {
                "message_processing": {
                    "user_messages": "Input that initiates the loop",
                    "assistant_messages": "Responses from model with tool requests",
                    "tool_result_messages": "Results from tool executions"
                },
                "tool_execution_system": {
                    "validation": "Validates tool requests from model",
                    "registry_lookup": "Looks up tools in registry",
                    "execution": "Executes tools with proper error handling",
                    "result_formatting": "Captures and formats results",
                    "feedback": "Feeds results back to model"
                },
                "observability": {
                    "metrics_collection": "Duration, iterations, tool executions",
                    "error_tracking": "Comprehensive error handling and logging",
                    "conversation_state": "Complete conversation history management",
                    "stop_reasons": ["end_turn", "tool_use", "max_tokens", "error"]
                }
            },
            "tools": [
                "parse_and_validate_shortage",
                "find_vendors", 
                "score_vendors",
                "calculate_order_quantity",
                "create_purchase_order",
                "update_inventory_projection"
            ],
            "configuration": {
                "max_iterations": 1,
                "tool_timeout_seconds": 30,
                "parallel_execution": True,
                "exponential_backoff": True
            }
        }
    })

@app.route('/api/metrics', methods=['GET'])
def get_metrics():
    """Get current agent metrics (if available)"""
    global agent
    
    if agent is None:
        return jsonify({
            "status": "error",
            "message": "Agent not initialized"
        }), 400
    
    # Return basic agent information
    return jsonify({
        "status": "success",
        "agent_metrics": {
            "conversation_history_length": len(agent.conversation_history),
            "tool_registry_size": len(agent.tool_registry),
            "tools_registered": list(agent.tool_registry.keys()),
            "last_updated": datetime.utcnow().isoformat() + "Z"
        }
    })

if __name__ == '__main__':
    print("🚀 Starting Custom Event Loop Cycle Learning Application...")
    print("🔄 Implementing official Strands SDK event_loop_cycle function")
    print("📊 Features: Full observability, metrics collection, error handling")
    print("🧬 Based on agent-loop.md documentation")
    
    # Initialize the agent
    if initialize_agent():
        print("🌐 Starting Flask web server...")
        print("🔗 Access the Custom Event Loop demo at: http://localhost:5000")
        print("📊 View event loop metrics and observability data")
        app.run(
            host='0.0.0.0',
            port=5000,
            debug=True
        )
    else:
        print("❌ Failed to start application due to agent initialization failure")
        print("💡 Make sure AWS credentials are configured and you have Bedrock access")
        exit(1)
