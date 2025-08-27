# 🧬 Amazon Strands SDK Learning Application

A comprehensive web application to learn and test the **Amazon Strands Agents SDK** - Amazon's powerful framework for building AI agents that can reason, plan, and execute complex tasks.

## 🚀 What You'll Learn

This application demonstrates:

- **Agent Loop Architecture**: PLAN → EXECUTE → REFLECT pattern
- **Tool Integration**: How agents use tools to perform specific tasks
- **Multi-step Reasoning**: Complex decision-making processes
- **Structured Output**: JSON-based agent responses
- **Real-time Streaming**: Live agent reasoning progress
- **Web Integration**: Flask backend with modern React-like frontend

## 🏥 Use Case: Medicine Procurement Agent

The demo implements an **Automated Medicine Procurement Agent** that:

1. **Analyzes** inventory shortage alerts
2. **Searches** for suitable vendors
3. **Scores** vendors based on price, delivery, and rating
4. **Calculates** optimal order quantities
5. **Creates** purchase orders or escalates issues
6. **Provides** transparent reasoning and audit trails

## 🛠️ Prerequisites

### AWS Setup
- **AWS Account** with access to Amazon Bedrock
- **Amazon Bedrock Access** to `anthropic.claude-3-5-sonnet-20241022-v2:0` model
- **AWS Credentials** configured (via AWS CLI or environment variables)
- **IAM Permissions** for Bedrock service

### Python Environment
- **Python 3.8+** (recommended: Python 3.9+)
- **pip** package manager
- **Virtual environment** (recommended)

## 📦 Installation

### 1. Clone and Setup
```bash
git clone <your-repo-url>
cd learning-strands

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 2. AWS Configuration
```bash
# Configure AWS credentials
aws configure

# Set your AWS region (must have Bedrock access)
export AWS_REGION=us-east-1  # or your preferred region
```

### 3. Environment Variables
Create a `.env` file (optional):
```bash
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=your_access_key
AWS_SECRET_ACCESS_KEY=your_secret_key
```

## 🚀 Running the Application

### Option 1: Quick Start (Recommended)
```bash
./start.sh
```

### Option 2: Manual Start
```bash
# Activate virtual environment
source venv/bin/activate

# Start the web server
python app.py
```

The application will:
1. Initialize the Strands agent with Anthropic Claude 3.5 Sonnet
2. Start Flask web server on `http://localhost:5000`
3. Display startup status in the terminal

### Access the Web Interface
Open your browser and navigate to:
```
http://localhost:5000
```

## 🎯 How to Use

### 1. View Current Inventory
- The dashboard shows real-time inventory status
- Each medicine displays current quantity, thresholds, usage rates, and storage capacity

### 2. Trigger AI Agent Analysis
1. **Select Medicine**: Choose from available inventory items
2. **Set Urgency**: LOW, MEDIUM, or HIGH priority
3. **Enter Quantities**: Current stock and minimum threshold
4. **Click "Trigger AI Agent Analysis"**

### 3. Watch the Agent Work
- **Real-time Streaming**: See the agent's reasoning process
- **Tool Usage**: Watch as it calls various tools
- **Decision Making**: Observe the PLAN → EXECUTE → REFLECT loop

### 4. Review Results
- **Purchase Order**: Vendor selection, quantities, pricing
- **Reasoning**: Clear explanation of decisions
- **Vendor Comparison**: Scored and ranked suppliers
- **Audit Trail**: Complete execution history

## 🔧 Standalone Testing

You can also test the agent directly from the command line:

```bash
# Test the agent directly
python agent.py

# Or test via the web interface at http://localhost:5000
```

## 🏗️ Project Structure

```
learning-strands/
├── 📄 app.py                    # Main Flask web application
├── 🤖 agent.py                  # Custom Strands agent implementation
├── 🩺 medicine_agent.py         # Medicine agent tools & inventory
├── 📋 requirements.txt          # Python dependencies
├── 🚀 start.sh                  # Quick setup script
├── 📖 README.md                 # This documentation
├── 📊 test_setup.py             # Environment validation
├── 📚 agent-loop.md             # Official Strands documentation
└── 📁 templates/
    └── 🌐 index.html            # Web interface
```

### Core Components

**🌐 Web Layer**
- **`app.py`**: Flask application with API endpoints
- **`templates/index.html`**: Modern responsive web interface

**🤖 Agent Layer**  
- **`agent.py`**: Custom Event Loop Cycle implementation
- **`medicine_agent.py`**: Domain-specific tools and data

**🔧 Infrastructure**
- **`requirements.txt`**: All Python dependencies
- **`start.sh`**: Automated setup and launch script

## 🧠 Understanding the Event Loop Cycle

This implementation follows the official **Strands SDK Event Loop Cycle** pattern:

### Phase 1: RECEIVE
- Process user input and context
- Parse the inventory shortage alert

### Phase 2: REASON  
- Analyze the situation with the language model
- Understand urgency and requirements

### Phase 3: TOOL SELECTION
- Decide which tools to use based on analysis
- Plan the execution sequence

### Phase 4: TOOL EXECUTION
```python
# Agent calls tools in sequence
parse_and_validate_shortage(alert_json)
calculate_order_quantity(...)
find_vendors(medicine_name, min_qty)
score_vendors(offers, weights)
create_purchase_order(...)
update_inventory_projection(...)
```

### Phase 5: ITERATIVE REASONING
- Process tool results and continue if needed
- Make decisions based on gathered data

### Phase 6: RESPONSE
- Generate final structured JSON response
- Provide reasoning, audit trail, and decision

## 🔍 Key Features

### Tool Integration
- **`@tool` Decorator**: Easy tool registration
- **Type Hints**: Full type safety and validation
- **Error Handling**: Graceful failure management
- **Return Values**: Structured data exchange

### Streaming Support
- **Real-time Updates**: See agent progress live
- **Callback Handlers**: Customizable progress tracking
- **Rich Output**: Formatted terminal display

### Structured Output
- **JSON Schema**: Consistent response format
- **Validation**: Input/output validation
- **Audit Trails**: Complete execution history

## 🚨 Troubleshooting

### Common Issues

#### 1. AWS Credentials
```bash
# Verify AWS configuration
aws sts get-caller-identity

# Check Bedrock access
aws bedrock list-foundation-models --region us-east-1
```

#### 2. Model Access
```bash
# Ensure you have access to Claude 3.5 Sonnet
aws bedrock list-foundation-models --region us-east-1 | grep claude-3-5-sonnet
```

#### 3. Dependencies
```bash
# Reinstall if needed
pip uninstall strands-agents strands-agents-tools
pip install -r requirements.txt
```

#### 4. Port Conflicts
```bash
# Check if port 5000 is in use
lsof -i :5000

# Kill process if needed
kill -9 <PID>
```

### Debug Mode
Enable detailed logging:
```python
# In app.py, set debug=True
app.run(host='0.0.0.0', port=5000, debug=True)
```

## 📚 Learning Resources

### Official Documentation
- [Amazon Strands SDK Documentation](https://docs.aws.amazon.com/strands/)
- [Amazon Bedrock Models](https://docs.aws.amazon.com/bedrock/)
- [Strands Agents Examples](https://github.com/aws/strands-agents)

### Key Concepts
- **Agent Loop**: The core reasoning pattern
- **Tool Calling**: How agents use external functions
- **System Prompts**: Instructions that guide agent behavior
- **Streaming**: Real-time agent progress monitoring

### Advanced Topics
- **Custom Tools**: Building specialized functions
- **Tool Chaining**: Complex multi-step workflows
- **Error Handling**: Robust agent behavior
- **Performance Optimization**: Efficient agent execution

## 🤝 Contributing

Feel free to:
- **Report Issues**: Create GitHub issues for bugs
- **Suggest Features**: Propose new learning scenarios
- **Submit PRs**: Contribute improvements
- **Share Examples**: Add new agent use cases

## 📄 License

This project is for educational purposes. Please refer to Amazon's licensing terms for the Strands SDK.

## 🙏 Acknowledgments

- **Amazon Web Services** for the Strands SDK
- **Amazon Bedrock** team for the Claude 3.5 Sonnet model access
- **Anthropic** for the Claude 3.5 Sonnet model
- **Open Source Community** for the supporting libraries

---

**Happy Learning! 🚀**

Start with the basic inventory shortage scenario, then experiment with different parameters to see how the AI agent adapts its reasoning and decision-making process.
