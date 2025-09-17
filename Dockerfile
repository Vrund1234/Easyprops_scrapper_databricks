# Dockerfile

# Use an official Python runtime as a parent image
FROM python:3.13

# Set the working directory in the container
WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Prevent prompts during apt-get install
# Copy the requirements file into the container
COPY requirements.txt .

# Install system dependencies, including the Microsoft ODBC Driver 18
RUN apt-get update && apt-get install -y curl gnupg && \
    curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg && \
    curl -fsSL https://packages.microsoft.com/config/debian/12/prod.list > /etc/apt/sources.list.d/mssql-release.list && \
    apt-get update && \
    ACCEPT_EULA=Y apt-get install -y msodbcsql18 && \
    apt-get install -y \
    unixodbc-dev \
    tesseract-ocr \
    gcc \
    g++ \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt


# Copy the rest of your application's code into the container
COPY . .

# Expose the port Streamlit runs on
EXPOSE 8501

# Command to run the Streamlit app when the container launches
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]