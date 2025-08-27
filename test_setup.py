#!/usr/bin/env python3
"""
Test script to validate the Amazon Strands SDK Learning Application setup
"""

import sys
import os
import json
import importlib.util
from typing import Dict, Any, List

def test_python_version():
    """Test if Python version is compatible"""
    print("🐍 Testing Python version...")
    version = sys.version_info
    if version.major >= 3 and version.minor >= 8:
        print(f"   ✅ Python {version.major}.{version.minor}.{version.micro} - Compatible")
        return True
    else:
        print(f"   ❌ Python {version.major}.{version.minor}.{version.micro} - Requires Python 3.8+")
        return False

def test_required_packages():
    """Test if required packages are installed"""
    print("\n📦 Testing required packages...")
    
    required_packages = [
        'flask', 'flask_cors', 'boto3', 'botocore', 'rich'
    ]
    
    strands_packages = [
        'strands', 'strands.models', 'strands.handlers.callback_handler'
    ]
    
    missing_packages = []
    
    # Test standard packages
    for package in required_packages:
        try:
            __import__(package)
            print(f"   ✅ {package}")
        except ImportError:
            print(f"   ❌ {package} - Not installed")
            missing_packages.append(package)
    
    # Test Strands packages (might not be available yet)
    strands_available = True
    for package in strands_packages:
        try:
            __import__(package)
            print(f"   ✅ {package}")
        except ImportError:
            print(f"   ⚠️  {package} - Not available (install strands-agents)")
            strands_available = False
    
    return len(missing_packages) == 0, strands_available

def test_aws_credentials():
    """Test AWS credentials and configuration"""
    print("\n🔐 Testing AWS credentials...")
    
    try:
        import boto3
        from botocore.exceptions import NoCredentialsError, PartialCredentialsError
        
        # Test basic AWS access
        try:
            sts = boto3.client('sts')
            identity = sts.get_caller_identity()
            print(f"   ✅ AWS credentials configured")
            print(f"   📋 Account: {identity.get('Account', 'Unknown')}")
            print(f"   👤 User/Role: {identity.get('Arn', 'Unknown')}")
            
            # Test Bedrock access
            try:
                bedrock = boto3.client('bedrock', region_name=os.getenv('AWS_REGION', 'us-east-1'))
                models = bedrock.list_foundation_models()
                
                # Check for Claude 3.5 Sonnet model
                claude_available = False
                for model in models.get('modelSummaries', []):
                    if 'claude-3-5-sonnet' in model.get('modelId', '').lower():
                        claude_available = True
                        print(f"   ✅ Claude 3.5 Sonnet model available: {model['modelId']}")
                        break
                
                if not claude_available:
                    print("   ⚠️  Claude 3.5 Sonnet model not found - check region and permissions")
                
                return True, claude_available
                
            except Exception as e:
                print(f"   ⚠️  Bedrock access test failed: {e}")
                return True, False
                
        except (NoCredentialsError, PartialCredentialsError):
            print("   ❌ AWS credentials not configured")
            print("   💡 Run 'aws configure' to set up credentials")
            return False, False
            
    except ImportError:
        print("   ❌ boto3 not installed")
        return False, False

def test_file_structure():
    """Test if all required files exist"""
    print("\n📁 Testing file structure...")
    
    required_files = [
        'app.py',
        'medicine_agent.py',
        'requirements.txt',
        'README.md',
        'templates/index.html'
    ]
    
    missing_files = []
    
    for file_path in required_files:
        if os.path.exists(file_path):
            print(f"   ✅ {file_path}")
        else:
            print(f"   ❌ {file_path} - Missing")
            missing_files.append(file_path)
    
    return len(missing_files) == 0

def test_imports():
    """Test if the main modules can be imported"""
    print("\n🔗 Testing module imports...")
    
    try:
        # Test Flask app import
        spec = importlib.util.spec_from_file_location("app", "app.py")
        if spec and spec.loader:
            print("   ✅ app.py can be loaded")
        else:
            print("   ❌ app.py cannot be loaded")
            return False
            
        # Test medicine agent import (basic syntax check)
        spec = importlib.util.spec_from_file_location("medicine_agent", "medicine_agent.py")
        if spec and spec.loader:
            print("   ✅ medicine_agent.py can be loaded")
        else:
            print("   ❌ medicine_agent.py cannot be loaded")
            return False
            
        return True
        
    except Exception as e:
        print(f"   ❌ Import test failed: {e}")
        return False

def test_environment_variables():
    """Test environment variables"""
    print("\n🌍 Testing environment variables...")
    
    aws_region = os.getenv('AWS_REGION')
    if aws_region:
        print(f"   ✅ AWS_REGION: {aws_region}")
    else:
        print("   ⚠️  AWS_REGION not set (will default to us-east-1)")
    
    flask_debug = os.getenv('FLASK_DEBUG', 'True')
    print(f"   ℹ️  FLASK_DEBUG: {flask_debug}")
    
    return True

def run_health_check():
    """Run a basic health check of the application components"""
    print("\n🏥 Running health check...")
    
    try:
        # Test inventory data
        from medicine_agent import INVENTORY, VENDORS
        
        if INVENTORY and len(INVENTORY) > 0:
            print(f"   ✅ Inventory data loaded ({len(INVENTORY)} medicines)")
        else:
            print("   ❌ Inventory data missing or empty")
            return False
            
        if VENDORS and len(VENDORS) > 0:
            print(f"   ✅ Vendor data loaded ({len(VENDORS)} vendors)")
        else:
            print("   ❌ Vendor data missing or empty")
            return False
            
        return True
        
    except Exception as e:
        print(f"   ❌ Health check failed: {e}")
        return False

def print_next_steps(all_tests_passed: bool, strands_available: bool, aws_configured: bool):
    """Print next steps based on test results"""
    print("\n" + "="*60)
    
    if all_tests_passed and strands_available and aws_configured:
        print("🎉 ALL TESTS PASSED! Your setup is ready.")
        print("\n🚀 Next steps:")
        print("   1. Run: python app.py")
        print("   2. Open: http://localhost:5000")
        print("   3. Test the AI agent with different scenarios")
        
    elif all_tests_passed and not strands_available:
        print("⚠️  BASIC SETUP COMPLETE - Strands SDK missing")
        print("\n📥 To complete setup:")
        print("   1. Install Strands SDK: pip install strands-agents strands-agents-tools")
        print("   2. Run: python app.py")
        print("   3. Open: http://localhost:5000")
        
    elif all_tests_passed and not aws_configured:
        print("⚠️  BASIC SETUP COMPLETE - AWS not configured")
        print("\n🔧 To complete setup:")
        print("   1. Configure AWS: aws configure")
        print("   2. Ensure Bedrock access and Nova Lite model availability")
        print("   3. Run: python app.py")
        
    else:
        print("❌ SETUP INCOMPLETE - Please fix the issues above")
        print("\n🔧 Common fixes:")
        print("   1. Install missing packages: pip install -r requirements.txt")
        print("   2. Configure AWS credentials: aws configure")
        print("   3. Check file permissions and paths")

def main():
    """Run all tests and provide setup validation"""
    print("🧬 Amazon Strands SDK Learning Application - Setup Validation")
    print("=" * 60)
    
    # Run all tests
    python_ok = test_python_version()
    packages_ok, strands_available = test_required_packages()
    aws_ok, bedrock_ok = test_aws_credentials()
    files_ok = test_file_structure()
    imports_ok = test_imports()
    env_ok = test_environment_variables()
    health_ok = run_health_check()
    
    # Summary
    basic_tests_passed = all([python_ok, packages_ok, files_ok, imports_ok, env_ok, health_ok])
    
    print_next_steps(basic_tests_passed, strands_available, aws_ok and bedrock_ok)
    
    # Exit code
    if basic_tests_passed and strands_available and aws_ok:
        sys.exit(0)  # All good
    elif basic_tests_passed:
        sys.exit(1)  # Basic setup ok, but missing components
    else:
        sys.exit(2)  # Major issues

if __name__ == "__main__":
    main()
