import os
from dotenv import load_dotenv
from openai import OpenAI
from config import ROOT
load_dotenv(ROOT/'.env')
def client(key=None): return OpenAI(api_key=key or os.environ['DEEPSEEK_API_KEY'],base_url=os.getenv('DEEPSEEK_BASE_URL','https://api.deepseek.com'),timeout=45,max_retries=1)
def model(): return os.getenv('DEEPSEEK_MODEL','deepseek-chat')
