import streamlit as st
import pandas as pd
import google.generativeai as genai
from PIL import Image
import io
import json
import re

# --- 1. KONFIGURASJON ---
st.set_page_config(
    page_title="Kursfortegnelse Scanner",
    page_icon="⚡",
    layout="wide"
)

# --- 2. HJELPEFUNKSJONER ---

def init_session_state():
    """Initialiserer session state variabler hvis de ikke finnes."""
    if 'circuits_df' not in st.session_state:
        # Definerer kolonnene basert på React-koden
        st.session_state.circuits_df = pd.DataFrame(columns=[
            'kursNr', 'betegnelse', 'vern', 'installasjonsMetode', 
            'kabelLengde', 'kabelType', 'tverrsnitt', 'rekkeklemme'
        ])
    if 'processed' not in st.session_state:
        st.session_state.processed = False

def natural_sort_key(s):
    """Hjelpefunksjon for å sortere kursnummer naturlig (f.eks. 1, 2, 10 istedenfor 1, 10, 2)."""
    if not isinstance(s, str):
        return [s]
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', s)]

def extract_json_from_response(text):
    """Renser Gemini-responsen for å finne JSON."""
    try:
        # Prøv å parse direkte først
        return json.loads(text)
    except json.JSONDecodeError:
        # Se etter JSON blokk ```json ... ```
        match = re.search(r'```json\s*(.*?)\s*```', text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
        # Se etter første { og siste }
        match = re.search(r'(\{.*\}|\[.*\])', text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
        return []

def analyze_images_with_gemini(api_key, images):
    """Sender bilder til Gemini API og ber om strukturert data."""
    genai.configure(api_key=api_key)
    
    # Bruk Flash-modellen for hastighet og kostnad, eller Pro for bedre presisjon
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    prompt = """
    Se på dette bildet av en elektrisk kursfortegnelse. 
    Trekk ut data for hver rad/kurs og returner det som en liste med JSON-objekter.
    
    Bruk nøyaktig disse nøklene i JSON-objektene:
    - "kursNr" (Kursnummer)
    - "betegnelse" (Hva kursen går til/tekst)
    - "vern" (Sikringsstørrelse/karakteristikk, f.eks. "16A C")
    - "installasjonsMetode" (f.eks A1, C, etc)
    - "kabelLengde"
    - "kabelType" (f.eks. PR, PFSP)
    - "tverrsnitt" (f.eks. 2x2.5+J)
    - "rekkeklemme"
    
    Hvis et felt er tomt i bildet, la det være en tom streng "".
    Returner KUN JSON-listen, ingen annen tekst.
    """
    
    all_circuits = []
    
    # Prosesser hvert bilde (Gemini kan ta flere, men loop er tryggere for store filer)
    for img in images:
        try:
            response = model.generate_content([prompt, img])
            data = extract_json_from_response(response.text)
            if isinstance(data, list):
                all_circuits.extend(data)
            elif isinstance(data, dict):
                all_circuits.append(data) # Hvis API returnerer ett objekt
        except Exception as e:
            st.error(f"Feil ved prosessering av et bilde: {str(e)}")
            
    return all_circuits

def to_excel(df):
    """Konverterer DataFrame til Excel bytes."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Kursfortegnelse')
    return output.getvalue()

def to_csv(df):
    """Konverterer DataFrame til CSV string."""
    return df.to_csv(index=False).encode('utf-8')

# --- 3. HOVEDAPPLIKASJON ---

def main():
    init_session_state()

    # --- SIDEBAR ---
    with st.sidebar:
        st.title("Innstillinger")
        api_key = st.text_input("Gemini API Key", type="password", help="Hent nøkkel fra aistudio.google.com")
        
        st.info("""
        **Slik bruker du appen:**
        1. Legg inn din Google Gemini API nøkkel.
        2. Last opp bilde(r) av kursfortegnelsen.
        3. Klikk "Trekk ut data".
        4. Se over tabellen og gjør rettelser.
        5. Last ned som Excel eller CSV.
        """)
        st.markdown("---")
        if st.button("Nullstill alt 🗑️"):
            st.session_state.circuits_df = pd.DataFrame(columns=st.session_state.circuits_df.columns)
            st.session_state.processed = False
            st.rerun()

    # --- HEADER ---
    col1, col2 = st.columns([1, 5])
    with col1:
        st.markdown("# ⚡")
    with col2:
        st.title("Kursfortegnelse Scanner")
    
    st.markdown("Last opp bilder av sikringsskapskjemaer, og la AI gjøre jobben med å digitalisere dem.")

    # --- STEG 1: OPPLASTING ---
    st.subheader("1. Last opp bilder")
    uploaded_files = st.file_uploader("Velg bilder (JPG, PNG)", type=['png', 'jpg', 'jpeg'], accept_multiple_files=True)

    # Vis miniatyrbilder
    if uploaded_files:
        cols = st.columns(min(len(uploaded_files), 4))
        for i, file in enumerate(uploaded_files):
            image = Image.open(file)
            cols[i % 4].image(image, caption=file.name, use_container_width=True)

        # --- KNAPP: PROSESSER ---
        if not st.session_state.processed and api_key:
            if st.button("Start Analyse 🚀", type="primary", use_container_width=True):
                if not api_key:
                    st.error("Du må legge inn en API-nøkkel i menyen til venstre først.")
                else:
                    with st.spinner("Analyserer bilder med AI... Dette kan ta noen sekunder."):
                        try:
                            # Klargjør bilder for Gemini
                            pil_images = [Image.open(f) for f in uploaded_files]
                            
                            # Kjør AI
                            raw_data = analyze_images_with_gemini(api_key, pil_images)
                            
                            if raw_data:
                                # Opprett DataFrame
                                new_df = pd.DataFrame(raw_data)
                                
                                # Sørg for at alle kolonner finnes
                                for col in st.session_state.circuits_df.columns:
                                    if col not in new_df.columns:
                                        new_df[col] = ""
                                
                                # Filtrer og rekkefølge
                                new_df = new_df[st.session_state.circuits_df.columns]
                                
                                # Sortering (Naturlig sortering på kursNr)
                                new_df['sort_key'] = new_df['kursNr'].apply(natural_sort_key)
                                new_df = new_df.sort_values('sort_key').drop('sort_key', axis=1)
                                
                                st.session_state.circuits_df = new_df
                                st.session_state.processed = True
                                st.success("Analyse fullført! Se over dataene nedenfor.")
                                st.rerun()
                            else:
                                st.warning("Fant ingen data i bildene. Prøv igjen med klarere bilder.")
                                
                        except Exception as e:
                            st.error(f"En feil oppstod: {str(e)}")
        elif not api_key and uploaded_files:
            st.warning("👈 Vennligst legg inn din Gemini API-nøkkel i sidebaren for å starte.")

    # --- STEG 2: REDIGERING ---
    if not st.session_state.circuits_df.empty or st.session_state.processed:
        st.divider()
        st.subheader("2. Se over og rediger")
        
        # Redigerbar datatabell (Dette erstatter CircuitTable komponenten)
        edited_df = st.data_editor(
            st.session_state.circuits_df,
            num_rows="dynamic", # Tillater å legge til/slette rader
            use_container_width=True,
            column_config={
                "kursNr": st.column_config.TextColumn("Kurs Nr"),
                "betegnelse": st.column_config.TextColumn("Betegnelse", width="large"),
                "vern": "Vern",
                "installasjonsMetode": "Inst. Metode",
                "kabelLengde": "Lengde",
                "kabelType": "Kabeltype",
                "tverrsnitt": "Tverrsnitt",
                "rekkeklemme": "Rekkeklemme"
            },
            key="editor"
        )
        
        # Oppdater session state hvis brukeren redigerer
        if not edited_df.equals(st.session_state.circuits_df):
            st.session_state.circuits_df = edited_df

        # --- STEG 3: EKSPORT ---
        st.divider()
        st.subheader("3. Eksport")
        
        col_exp1, col_exp2, col_exp3 = st.columns(3)
        
        # Excel Eksport
        with col_exp1:
            excel_data = to_excel(edited_df)
            st.download_button(
                label="📥 Last ned Excel",
                data=excel_data,
                file_name="kursfortegnelse.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
            
        # CSV Eksport
        with col_exp2:
            csv_data = to_csv(edited_df)
            st.download_button(
                label="📄 Last ned CSV",
                data=csv_data,
                file_name="kursfortegnelse.csv",
                mime="text/csv",
                use_container_width=True
            )
            
        # E-post (Mailto link)
        with col_exp3:
            # Lager en mailto link (Streamlit kan ikke sende epost direkte uten SMTP server oppsett)
            subject = "Kursfortegnelse Eksport"
            body = "Hei,%0D%0A%0D%0AVedlagt følger data fra kursfortegnelsen.%0D%0A%0D%0A(Husk å legge ved den nedlastede filen manuelt)."
            mailto_link = f"mailto:?subject={subject}&body={body}"
            
            st.markdown(
                f"""
                <a href="{mailto_link}" target="_blank" style="text-decoration: none;">
                    <div style="width: 100%; background-color: #4F46E5; color: white; padding: 0.55rem; border-radius: 0.5rem; text-align: center; font-weight: 600;">
                        ✉️ Send E-post
                    </div>
                </a>
                <div style="text-align: center; font-size: 0.8rem; color: gray; margin-top: 5px;">Åpner e-postklienten din</div>
                """, 
                unsafe_allow_html=True
            )

if __name__ == "__main__":
    main()