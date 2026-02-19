#!/usr/bin/env python3
"""
Run script for the HR Voice Agent application.
Supports --local, --dev, and --prod flags to set the environment.
"""

import os
import sys
import argparse
import uvicorn
from loguru import logger

def main():
    parser = argparse.ArgumentParser(description='Run the HR Voice Agent application')
    parser.add_argument(
        '--local',
        action='store_true',
        help='Run with local configuration'
    )
    parser.add_argument(
        '--dev',
        action='store_true',
        help='Run with development configuration'
    )
    parser.add_argument(
        '--prod',
        action='store_true',
        help='Run with production configuration'
    )
    parser.add_argument(
        '--host',
        type=str,
        default='0.0.0.0',
        help='Host to bind to (default: 0.0.0.0)'
    )
    parser.add_argument(
        '--port',
        type=int,
        default=8000,
        help='Port to bind to (default: 8000)'
    )
    parser.add_argument(
        '--reload',
        action='store_true',
        help='Enable auto-reload on code changes'
    )
    
    args = parser.parse_args()
    
    # Determine environment based on flags
    env = None
    if args.local:
        env = 'local'
    elif args.dev:
        env = 'development'
    elif args.prod:
        env = 'production'
    else:
        # Default to local if no flag is provided
        env = os.getenv('ENV', 'local')
    
    # Set the ENV environment variable before importing config
    os.environ['ENV'] = env
    
    # Log environment and startup info
    logger.info("=" * 60)
    logger.info(f"🚀 Starting HR Voice Agent")
    logger.info(f"📦 Environment: {env.upper()}")
    logger.info(f"📍 Host: {args.host}")
    logger.info(f"🔌 Port: {args.port}")
    logger.info(f"🔄 Reload: {'enabled' if args.reload else 'disabled'}")
    logger.info("=" * 60)
    
    # Run uvicorn
    uvicorn.run(
        "main:app",
        host=args.host,
        port=args.port,
        reload=args.reload
    )

if __name__ == "__main__":
    main()

