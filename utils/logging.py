# ╔══════════════════════════════════════════════════════════════╗
# ║                    OXELATE DISCORD BOT                       ║
# ║          Original Developer & Sole Owner: Aisenzo4sure       ║
# ║                                                              ║
# ║  Copyright (c) 2025 Aisenzo4sure — All Rights Reserved       ║
# ║  Unauthorized copying, redistribution, or reuse of this      ║
# ║  source code, in whole or in part, is strictly prohibited.   ║
# ║                                                              ║
# ║  GitHub: https://github.com/Aisenzo4sure                     ║
# ╚══════════════════════════════════════════════════════════════╝

# modules/logging.py
from colorama import Fore, Style
import datetime
import os
import pytz

dhaka_tz = pytz.timezone('Asia/Dhaka')

class Logger:
    def __init__(self) -> None:
        # Create logs folder if it doesn't exist
        if not os.path.exists("logs"):
            os.makedirs("logs")
        
        # Create a new log file with UTF-8 encoding
        self.logging_file = f"logs/{datetime.datetime.now(dhaka_tz).strftime('%Y-%m-%d %H-%M-%S')}.log"
        self.file = open(self.logging_file, "w", encoding="utf-8")
        self.log(f"Log file created at {datetime.datetime.now(dhaka_tz)}\n", "INFO")
    
    def log(self, message, level="INFO"):
        timestamp = datetime.datetime.now(dhaka_tz).strftime('%Y-%m-%d %H:%M:%S')
        log_entry = f"[{timestamp}] [{level}] {message}\n"
        if level == "INFO":
            log_color = Fore.BLUE
        elif level == "WARNING":
            log_color = Fore.YELLOW
        elif level == "ERROR":
            log_color = Fore.RED
        else:
            log_color = Fore.WHITE
        print(f"{log_color}{log_entry}{Style.RESET_ALL}", end="")
        self.file.write(log_entry)
        self.file.flush()  # Ensure the log entry is written immediately
    
    def info(self, message):
        self.log(message, "INFO")
    
    def warning(self, message):
        self.log(message, "WARNING")
    
    def error(self, message):
        self.log(message, "ERROR")
    
    def close(self):
        self.file.write(f"Log file closed at {datetime.datetime.now(dhaka_tz)}\n")
        self.file.close()

# Create a global logger instance
logger = Logger()
