import streamlit as st
import pandas as pd
import pyodbc
import plotly.express as px
import os
from dotenv import load_dotenv
import datetime
import streamlit.components.v1 as components

# --------------------- PAGE CONFIG ---------------------
# st.set_page_config(page_title="EasyProps Dashboard", layout="wide", page_icon="🏠")
def render_dashboard():
    load_dotenv()

    # --------------------- DB CONNECTION ---------------------
    def get_conn():
        try:
            conn = pyodbc.connect(
                f"DRIVER={{ODBC Driver 18 for SQL Server}};"
                f"SERVER={os.getenv('DB_SERVER')},1433;"
                f"DATABASE={os.getenv('DB_NAME')};"
                f"UID={os.getenv('DB_USER')};"
                f"PWD={os.getenv('DB_PASSWORD')};"
                f"Encrypt={os.getenv('DB_ENCRYPT')};"
                f"TrustServerCertificate={os.getenv('DB_TRUST_CERT')};"
            )
            return conn
        except Exception as e:
            st.error(f"Database Connection Error: {e}")
            return None


    # --------------------- LOAD DATA ---------------------
    @st.cache_data(ttl=300)
    def load_data():
        conn = get_conn()
        if conn:
            df1 = pd.read_sql("SELECT * FROM transformed_data", conn)
            df2 = pd.read_sql("SELECT * FROM newspaper_meta_data", conn)
            conn.close()
            return df1, df2
        return pd.DataFrame(), pd.DataFrame()


    df, meta = load_data()

    if df.empty:
        st.warning("No data available. Please check database connection.")
        st.stop()

    # --------------------- DATA CLEANING & PREP ---------------------
    # Fix for TypeError: agg function failed [how->mean,dtype->object]
    if "SqFeet" in df.columns:
        df["SqFeet"] = pd.to_numeric(df["SqFeet"], errors='coerce')

    # Ensure Date column is datetime
    if "Newspaper_Date" in df.columns:
        df["Newspaper_Date"] = pd.to_datetime(df["Newspaper_Date"], errors='coerce')
        # Drop rows with invalid dates if any
        df = df.dropna(subset=["Newspaper_Date"])
        # Add Day of Week column
        df["Day_Name"] = df["Newspaper_Date"].dt.day_name()
        # Order for Day of Week
        day_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        df["Day_Name"] = pd.Categorical(df["Day_Name"], categories=day_order, ordered=True)

    # --------------------- DASHBOARD HEADER & FILTERS ---------------------
    # Create header with date filter on the right
    header_col1, header_col2 = st.columns([2, 1])

    with header_col1:
        st.title("📊 EasyProps – Real Estate Intelligence")
        st.markdown("### *Market Insights & Trends Dashboard*")

    with header_col2:
        # Clean, minimal date filter
        min_date = df["Newspaper_Date"].min().date()
        max_date = df["Newspaper_Date"].max().date()
        
        date_col1, date_col2 = st.columns(2)
        with date_col1:
            start_date = st.date_input("📅 From", value=min_date, min_value=min_date, max_value=max_date, key="start")
        with date_col2:
            end_date = st.date_input("📅 To", value=max_date, min_value=min_date, max_value=max_date, key="end")

    # Apply Date Filter
    mask = (df["Newspaper_Date"].dt.date >= start_date) & (df["Newspaper_Date"].dt.date <= end_date)
    df_filtered = df.loc[mask]

    st.markdown("---")

    # --------------------- TOP METRICS ---------------------
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Listings", f"{len(df_filtered):,}")
    # with col2:
    #     avg_price = df_filtered["Price"].mean() if "Price" in df_filtered.columns else 0
    #     st.metric("Avg Price (est)", f"₹{avg_price:,.0f}" if avg_price else "N/A")
    with col2:
        top_loc = df_filtered["Locality"].mode()[0] if not df_filtered.empty else "N/A"
        st.metric("Top Hotspot", top_loc)
    with col3:
        top_source = df_filtered["Author_Name"].mode()[0] if not df_filtered.empty else "N/A"
        st.metric("Top Source", top_source)

    st.markdown("---")

    # --------------------- NEWSPAPER LISTING CARDS ---------------------
    st.subheader("📰 Listings by Newspaper Source")

    # Get newspaper counts
    if "Author_Name" in df_filtered.columns:
        newspaper_counts = df_filtered["Author_Name"].value_counts()
        
        # Create columns based on number of newspapers (max 4 per row)
        num_newspapers = len(newspaper_counts)
        
        # Display in rows of 4
        for i in range(0, num_newspapers, 4):
            cols = st.columns(4)
            for j, (newspaper, count) in enumerate(list(newspaper_counts.items())[i:i+4]):
                with cols[j]:
                    st.metric(
                        label=f"📰 {newspaper}",
                        value=f"{count:,}",
                        delta=f"{(count/len(df_filtered)*100):.1f}% of total"
                    )

    st.markdown("---")

    # --------------------- ROW 1: HOTSPOTS ---------------------
    st.subheader("🔥 Top Hotspot Localities")
    st.markdown("*Discover the most active real estate markets*")

    hotspot = df_filtered["Locality"].value_counts().reset_index()
    hotspot.columns = ["Locality", "Count"]

    # Create a more professional bar chart
    fig_hotspot = px.bar(
        hotspot.head(15), 
        x="Count", 
        y="Locality", 
        orientation='h',
        title="Top 15 Localities by Listing Volume",
        color="Count", 
        color_continuous_scale="Blues",
        text="Count"
    )

    # Update layout for professional appearance
    fig_hotspot.update_traces(
        texttemplate='%{text}',
        textposition='outside',
        marker_line_color='rgb(8,48,107)',
        marker_line_width=1.5
    )

    fig_hotspot.update_layout(
        yaxis={'categoryorder':'total ascending'},
        xaxis_title="Number of Listings",
        yaxis_title="",
        font=dict(size=12),
        plot_bgcolor='rgba(0,0,0,0)',
        paper_bgcolor='rgba(0,0,0,0)',
        height=500,
        showlegend=False,
        margin=dict(l=20, r=20, t=60, b=40)
    )

    fig_hotspot.update_xaxes(showgrid=True, gridwidth=1, gridcolor='LightGray')
    fig_hotspot.update_yaxes(showgrid=False)

    st.plotly_chart(fig_hotspot, use_container_width=True)

    # --------------------- ROW 1B: PROPERTY TYPE BY LOCALITY ---------------------
    st.subheader("🏘️ Property Type Distribution by Locality")
    st.markdown("*Breakdown of property types across top localities*")

    # Get top 15 localities
    top_15_localities = df_filtered["Locality"].value_counts().head(15).index

    # Filter data for top localities
    property_type_data = df_filtered[df_filtered["Locality"].isin(top_15_localities)].copy()

    # Smart categorization of property types
    def categorize_property_type(prop_type):
        if pd.isna(prop_type):
            return "Other"
        
        prop_type_lower = str(prop_type).lower()
        
        # Flat/Apartment category
        if any(keyword in prop_type_lower for keyword in ['flat', 'apartment', 'apt', 'bhk', 'bed', 'bedroom', 'tenament', 'ternament', 'room', 'b h k']):
            return "Flat/Apartment"
        
        # House/Villa category
        elif any(keyword in prop_type_lower for keyword in ['house', 'villa', 'bungalow', 'row house', 'duplex', 'બંગલો']):
            return "House/Villa"
        
        # Plot/Land category
        elif any(keyword in prop_type_lower for keyword in ['plot', 'land', 'site']):
            return "Plot/Land"
        
        # Commercial category
        elif any(keyword in prop_type_lower for keyword in ['office', 'shop', 'commercial', 'showroom', 'warehouse', 'godown', 'shed', 'cafe', 'restaurant', 'cabin', 'property', 'hotel', 'cellar']):
            return "Commercial"
        
        # Builder Floor
        elif any(keyword in prop_type_lower for keyword in ['builder floor', 'floor']):
            return "Builder Floor"

            # Builder Floor
        elif any(keyword in prop_type_lower for keyword in ['basement']):
            return "Basement"
        
        # Penthouse
        elif 'penthouse' in prop_type_lower:
            return "Penthouse"
        
        # Studio
        elif 'studio' in prop_type_lower:
            return "Studio"
        
        # Filter out PG/Hostel - return None to exclude
        elif any(keyword in prop_type_lower for keyword in ['pg', 'hostel', 'paying guest']):
            return None
        
        else:
            return prop_type_lower

    # Apply categorization
    property_type_data["Property_Category"] = property_type_data["Type"].apply(categorize_property_type)

    # Filter out None values (PG/Hostel and other excluded categories)
    property_type_data = property_type_data[property_type_data["Property_Category"].notna()]

    # Group by Locality and categorized Type
    property_counts = property_type_data.groupby(["Locality", "Property_Category"]).size().reset_index(name="Count")

    # Create a heatmap-style visualization
    fig_property_type = px.density_heatmap(
        property_counts,
        x="Property_Category",
        y="Locality",
        z="Count",
        title="Property Type Heatmap (Top 15 Localities)",
        color_continuous_scale="Teal",  # Matches dashboard theme (greens/blues)
        text_auto=True,
        height=500
    )

    fig_property_type.update_layout(
        xaxis_title="Property Category",
        yaxis_title="",
        font=dict(size=11),
        plot_bgcolor='rgba(0,0,0,0)',
        paper_bgcolor='rgba(0,0,0,0)',
        margin=dict(l=20, r=20, t=60, b=40)
    )

    st.plotly_chart(fig_property_type, use_container_width=True)

    # --------------------- ROW 2: NEWSPAPER ANALYSIS ---------------------
    st.subheader("📅 Newspaper Efficiency by Day of Week")
    day_news_counts = df_filtered.groupby(["Day_Name", "Author_Name"], observed=False).size().reset_index(name="Count")

    fig_day_news = px.bar(day_news_counts, x="Day_Name", y="Count", color="Author_Name",
                        barmode="group", title="Ad Volume: Day of Week vs Newspaper",
                        category_orders={"Day_Name": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]},
                        height=500)
    st.plotly_chart(fig_day_news, use_container_width=True)

    # --------------------- ROW 3: VELOCITY & SALE/RENT ---------------------
    c1, c2 = st.columns([2, 1])

    with c1:
        st.subheader("📈 New Listing Velocity")
        velocity = df_filtered.groupby("Newspaper_Date").size().reset_index(name="Listings")
        
        # Create an enhanced line chart with area fill
        fig_vel = px.area(
            velocity, 
            x="Newspaper_Date", 
            y="Listings", 
            title="Daily New Listings Trend",
            markers=True
        )
        
        # Update styling for better visual appeal
        fig_vel.update_traces(
            line=dict(color='#2196F3', width=3),
            fillcolor='rgba(33, 150, 243, 0.2)',
            marker=dict(size=6, color='#2196F3', line=dict(width=2, color='#FFFFFF')),
            hovertemplate='<b>Date:</b> %{x|%Y-%m-%d}<br><b>Listings:</b> %{y}<extra></extra>'
        )
        
        # Add range slider and better layout
        fig_vel.update_layout(
            plot_bgcolor='rgba(0,0,0,0)',
            paper_bgcolor='rgba(0,0,0,0)',
            xaxis=dict(
                rangeslider=dict(visible=False),
                showgrid=True,
                gridcolor='rgba(255,255,255,0.1)'
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor='rgba(255,255,255,0.1)'
            ),
            hovermode='x unified',
            margin=dict(l=20, r=20, t=60, b=20)
        )
        
        st.plotly_chart(fig_vel, use_container_width=True)

    with c2:
        st.subheader("📌 Sale vs Rent")
        if "Property_For" in df_filtered.columns:
            import json
            
            # Prepare data for Highcharts
            sr_counts = df_filtered["Property_For"].value_counts()
            data_for_chart = []
            
            # Define colors (Material Design Palette)
            # Updated keys to match actual data values: "For Sale", "For Rent"
            colors_map = {
                "For Sale": "#4CAF50",      # Green
                "For Rent": "#2196F3",      # Blue
                "For Sale/Rent": "#FFC107", # Amber/Gold
                "Sale": "#4CAF50",          # Fallback
                "Rent": "#2196F3",          # Fallback
                "Other": "#FFC107"          # Amber/Gold
            }
            
            for label, value in sr_counts.items():
                # robust color mapping
                color = colors_map.get(label, "#A0A0A0")
                if color == "#A0A0A0":
                    # Try partial match if exact match fails
                    if "Sale" in str(label): color = "#4CAF50"
                    elif "Rent" in str(label): color = "#2196F3"
                
                data_for_chart.append({
                    "name": label, 
                    "y": int(value), 
                    "color": color
                })
                
            # Convert to JSON for safe injection into JS
            chart_data_json = json.dumps(data_for_chart)
                
            # Highcharts 3D Donut HTML
            html_code = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <script src="https://code.highcharts.com/highcharts.js"></script>
                <script src="https://code.highcharts.com/highcharts-3d.js"></script>
                <style>
                    body {{ margin: 0; background-color: transparent; }}
                    #container {{ height: 350px; margin: 0 auto; }}
                </style>
            </head>
            <body>
                <div id="container"></div>
                <script>
                    Highcharts.chart('container', {{
                        chart: {{
                            type: 'pie',
                            options3d: {{
                                enabled: true,
                                alpha: 45
                            }},
                            backgroundColor: 'transparent'
                        }},
                        title: {{
                            text: null
                        }},
                        credits: {{
                            enabled: false
                        }},
                        plotOptions: {{
                            pie: {{
                                innerSize: 100,
                                depth: 60,
                                allowPointSelect: true,
                                cursor: 'pointer',
                                dataLabels: {{
                                    enabled: true,
                                    format: '<b>{{point.name}}</b><br>{{point.percentage:.1f}} %',
                                    distance: 15,
                                    style: {{
                                        fontSize: '12px',
                                        fontFamily: 'sans-serif',
                                        color: '#FFFFFF',
                                        textOutline: 'none'
                                    }}
                                }},
                                showInLegend: true
                            }}
                        }},
                        legend: {{
                            align: 'center',
                            verticalAlign: 'bottom',
                            layout: 'horizontal',
                            itemStyle: {{
                                fontSize: '12px',
                                fontWeight: 'normal',
                                color: '#FFFFFF'
                            }}
                        }},
                        series: [{{
                            name: 'Listings',
                            data: {chart_data_json}
                        }}]
                    }});
                </script>
            </body>
            </html>
            """
            
            # Render the HTML component
            components.html(html_code, height=360)
            
        else:
            st.info("Data unavailable")

    # --------------------- ROW 4: FURNISHING (Avg SqFt Removed) ---------------------
    st.subheader("🛋 Furnishing Trends")
    # Improved: 100% Stacked Bar Chart
    # Limit to top 20 localities for readability
    top_20_locs = df_filtered["Locality"].value_counts().head(20).index
    df_furn = df_filtered[df_filtered["Locality"].isin(top_20_locs)]

    # Filter out rows where Furnished_type is null or empty
    df_furn = df_furn[df_furn["Furnished_type"].notna()]
    df_furn = df_furn[df_furn["Furnished_type"].str.strip() != ""]

    # Calculate counts per locality and furnishing type
    furn_counts = df_furn.groupby(["Locality", "Furnished_type"]).size().reset_index(name="Count")

    # Define custom colors for furnishing types (sophisticated cyan/turquoise palette)
    furnishing_colors = {
        "Furnished": "#26C6DA",        # Cyan (bright, modern)
        "Fully Furnished": "#00838F",  # Dark Teal (premium/max - darker)
        "Semi-Furnished": "#80DEEA",   # Light Cyan (softer option)
        "Semi Furnished": "#80DEEA",   # Fallback for different naming
        "Unfurnished": "#90A4AE"       # Blue-gray for unfurnished
    }

    fig_furn = px.bar(furn_counts, x="Locality", y="Count", color="Furnished_type",
                    title="Furnishing Status Distribution (Top 20 Localities)",
                    barmode="stack", # Stacked bar
                    color_discrete_map=furnishing_colors,
                    category_orders={"Furnished_type": ["Unfurnished", "Semi-Furnished", "Furnished", "Fully Furnished"]})
    st.plotly_chart(fig_furn, use_container_width=True)

    # --------------------- ROW 5: BROKER DETECTION ---------------------
    st.subheader("📞 Top Advertisers (Potential Brokers)")
    phone_cols = ["Contact_Number_1", "Contact_Number_2", "Contact_Number_3", "Contact_Number_4"]
    existing_phone_cols = [c for c in phone_cols if c in df_filtered.columns]

    if existing_phone_cols:
        # Melt to keep Locality associated with phone number
        df_melted = df_filtered.melt(id_vars=["Locality"], value_vars=existing_phone_cols, value_name="Phone Number").dropna(subset=["Phone Number"])
        
        # Get top 15 phone numbers
        top_phones_series = df_melted["Phone Number"].value_counts().head(15)
        
        # Create a detailed table with localities
        broker_data = []
        for phone in top_phones_series.index:
            localities = df_melted[df_melted["Phone Number"] == phone]["Locality"].value_counts()
            locality_str = ", ".join([f"{loc} ({count})" for loc, count in localities.items()])
            broker_data.append({
                "Phone Number": phone,
                "Total Listings": top_phones_series[phone],
                "Localities": locality_str,
                "# of Localities": len(localities)
            })
        
        broker_df = pd.DataFrame(broker_data)
        
        # Display the table with styling
        st.dataframe(
            broker_df,
            use_container_width=True,
            height=600,
            column_config={
                "Phone Number": st.column_config.TextColumn("Phone Number", width="medium"),
                "Total Listings": st.column_config.NumberColumn("Total Listings", width="small"),
                "Localities": st.column_config.TextColumn("Localities (Count)", width="large"),
                "# of Localities": st.column_config.NumberColumn("# of Localities", width="small")
            }
        )
    else:
        st.warning("Phone number columns not found in data.")

    # --------------------- ROW 6: GEOGRAPHIC COVERAGE ---------------------
    st.subheader("🗺 Geographic Coverage")
    # Improved: Treemap for better hierarchy visualization
    # Group by City and Locality
    geo_counts = df_filtered.groupby(["City", "Locality"]).size().reset_index(name="Count")
    # Filter out small localities for cleaner chart
    geo_counts = geo_counts[geo_counts["Count"] > 1] 

    fig_geo = px.treemap(geo_counts, path=[px.Constant("All Cities"), "City", "Locality"], values="Count",
                        title="Listing Distribution by City & Locality",
                        color="Count", color_continuous_scale="RdBu")
    st.plotly_chart(fig_geo, use_container_width=True)