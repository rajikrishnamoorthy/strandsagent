#!/bin/bash

echo "🧬 Starting Amazon Strands SDK Learning Application..."
echo "=================================================="

# Check if Python is available
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is not installed or not in PATH"
    echo "Please install Python 3.8+ and try again"
    exit 1
fi

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "🔧 Activating virtual environment..."
source venv/bin/activate

# Install/upgrade dependencies
echo "📥 Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Check AWS configuration
echo "🔍 Checking AWS configuration..."
if ! aws sts get-caller-identity &> /dev/null; then
    echo "⚠️  AWS credentials not configured or invalid"
    echo "Please run 'aws configure' and set up your credentials"
    echo "Make sure you have access to Amazon Bedrock and the Nova Lite model"
    echo ""
    echo "You can still continue, but the agent may fail to initialize"
    read -p "Continue anyway? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

# Set default region if not set
if [ -z "$AWS_REGION" ]; then
    export AWS_REGION=us-east-1
    echo "🌍 Setting AWS_REGION to us-east-1 (default)"
fi

echo ""
echo "✅ Environment setup complete!"
echo "🚀 Starting Flask application..."
echo "🌐 Web interface will be available at: http://localhost:5000"
echo "📱 Press Ctrl+C to stop the application"
echo ""

# Start the application
python app.py
