import os
import sys
import time
from pathlib import Path
import streamlit as st

# Add project root to path for imports
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import (
    DEFAULT_WHISPER_MODEL,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    AVAILABLE_WHISPER_MODELS,
    AVAILABLE_COMPUTE_TYPES,
    DEFAULT_GROQ_MODEL,
    GROQ_API_KEY,
)
from core import (
    VideoTranscriber,
    SEOGenerator,
    scan_directory_for_videos,
    safe_rename_video,
    export_seo_metadata,
    sanitize_filename,
)

# Page Setup
st.set_page_config(
    page_title="YouTube SEO Automation Studio",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem;
        font-weight: 700;
        background: linear-gradient(90deg, #FF4B4B, #FF8533, #FFD700);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        color: #8E8EA0;
        font-size: 1.05rem;
        margin-bottom: 1.5rem;
    }
    .metric-card {
        background-color: #1E1E2E;
        padding: 1rem;
        border-radius: 10px;
        border: 1px solid #313244;
        margin-bottom: 1rem;
    }
    .badge-gpu {
        background-color: #1b4332;
        color: #74c69d;
        padding: 0.2rem 0.6rem;
        border-radius: 6px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .badge-groq {
        background-color: #3d1a24;
        color: #ff758f;
        padding: 0.2rem 0.6rem;
        border-radius: 6px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .stButton>button {
        border-radius: 8px;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)


# --- Cached Resources ---
@st.cache_resource(show_spinner=False)
def get_transcriber(model_size: str, device: str, compute_type: str):
    """Loads and caches the WhisperModel instance."""
    transcriber = VideoTranscriber(
        model_size=model_size,
        device=device,
        compute_type=compute_type
    )
    return transcriber


# --- Sidebar Configuration ---
with st.sidebar:
    st.image("https://img.icons8.com/color/96/youtube-play.png", width=50)
    st.markdown("### ⚙️ Engine Settings")

    # Groq API Configuration
    st.markdown("#### 🔑 Groq API")
    user_groq_key = st.text_input(
        "Groq API Key",
        value=GROQ_API_KEY,
        type="password",
        help="Get a free key at https://console.groq.com/keys"
    )
    if user_groq_key:
        os.environ["GROQ_API_KEY"] = user_groq_key
        st.markdown('<span class="badge-groq">Groq API Connected</span>', unsafe_allow_html=True)
    else:
        st.warning("⚠️ Groq API key required for SEO generation.")

    groq_models_list = [
        "openai/gpt-oss-20b",
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "gemma2-9b-it",
        "mixtral-8x7b-32768"
    ]
    
    default_idx = groq_models_list.index(DEFAULT_GROQ_MODEL) if DEFAULT_GROQ_MODEL in groq_models_list else 0
    groq_model = st.selectbox(
        "Groq Model",
        options=groq_models_list,
        index=default_idx
    )

    st.markdown("---")
    st.markdown("#### 🎙️ Local Whisper (faster-whisper)")
    
    # GPU / Device settings
    selected_device = st.selectbox(
        "Inference Device",
        options=["cuda", "cpu"],
        index=0 if DEFAULT_WHISPER_DEVICE == "cuda" else 1,
        help="Use CUDA for NVIDIA RTX GPU acceleration."
    )
    
    selected_model = st.selectbox(
        "Whisper Model Size",
        options=AVAILABLE_WHISPER_MODELS,
        index=AVAILABLE_WHISPER_MODELS.index(DEFAULT_WHISPER_MODEL) if DEFAULT_WHISPER_MODEL in AVAILABLE_WHISPER_MODELS else 3,
        help="medium is recommended for high accuracy and fast speed on 8GB VRAM."
    )

    selected_compute_type = st.selectbox(
        "Compute Precision",
        options=AVAILABLE_COMPUTE_TYPES,
        index=AVAILABLE_COMPUTE_TYPES.index(DEFAULT_WHISPER_COMPUTE_TYPE) if DEFAULT_WHISPER_COMPUTE_TYPE in AVAILABLE_COMPUTE_TYPES else 0,
        help="float16 is fastest on NVIDIA RTX GPUs. int8_float16 uses less VRAM."
    )

    if selected_device == "cuda":
        st.markdown('<span class="badge-gpu">NVIDIA RTX GPU (CUDA) Active</span>', unsafe_allow_html=True)

    st.markdown("---")
    st.markdown("💡 **Tip**: 8GB VRAM RTX GPU easily handles `medium` model with `float16` taking ~3GB VRAM.")


# --- Main Dashboard ---
st.markdown('<div class="main-header">🎬 YouTube SEO Automation Studio</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">GPU-accelerated local transcription + AI automated YouTube SEO metadata generator (Groq)</div>', unsafe_allow_html=True)

tab_single, tab_batch = st.tabs(["🎯 Single Video Mode", "📦 Batch Processing Mode"])


# ==============================================================================
# TAB 1: SINGLE VIDEO MODE
# ==============================================================================
with tab_single:
    col_input1, col_input2 = st.columns([2, 1])

    with col_input1:
        folder_path = st.text_input(
            "📁 Video Folder Path",
            value=str(Path.cwd()),
            placeholder="e.g. E:\\YouTube_Videos"
        )
    
    videos = []
    if folder_path and os.path.isdir(folder_path):
        videos = scan_directory_for_videos(folder_path)
    
    selected_video_info = None
    if videos:
        video_options = {f"{v['name']} ({v['size_mb']} MB)": v for v in videos}
        selected_key = st.selectbox("📹 Select a Video to Process", options=list(video_options.keys()))
        selected_video_info = video_options[selected_key]
    else:
        st.info("ℹ️ No video files (.mp4, .mkv, .mov) found in the specified folder.")

    if selected_video_info:
        st.markdown("---")
        col_preview, col_controls = st.columns([1.2, 1.8])

        with col_preview:
            st.markdown("##### 📺 Video Preview")
            try:
                st.video(selected_video_info["path"])
            except Exception:
                st.write(f"File: `{selected_video_info['name']}`")
            
            st.caption(f"Path: `{selected_video_info['path']}` | Size: `{selected_video_info['size_mb']} MB`")

        with col_controls:
            st.markdown("##### 📝 Additional Directives (Optional)")
            custom_instructions = st.text_area(
                "SEO Style or Target Audience Hints",
                placeholder="e.g. Target beginner developers, emphasize Python & AI, include high-energy hook.",
                height=80
            )

            start_btn = st.button("🚀 Transcribe & Generate SEO", type="primary", use_container_width=True)

        # Execution Flow
        if start_btn:
            if not user_groq_key:
                st.error("❌ Please provide a Groq API Key in the sidebar before generating SEO.")
            else:
                progress_bar = st.progress(0, text="Initializing faster-whisper model...")
                status_text = st.empty()

                def update_progress(pct, msg):
                    progress_bar.progress(pct, text=msg)
                    status_text.caption(f"⏱️ {msg}")

                try:
                    # Step 1: Transcription
                    t0 = time.time()
                    transcriber = get_transcriber(selected_model, selected_device, selected_compute_type)
                    transcript_res = transcriber.transcribe(
                        selected_video_info["path"],
                        progress_callback=update_progress
                    )
                    transcription_time = round(time.time() - t0, 2)

                    # Step 2: Groq SEO Generation
                    update_progress(0.92, f"Querying Groq ({groq_model}) for viral SEO metadata...")
                    seo_engine = SEOGenerator(api_key=user_groq_key, model=groq_model)
                    seo_res = seo_engine.generate_seo(
                        filename=selected_video_info["name"],
                        timestamped_transcript=transcript_res["timestamped_text"],
                        video_duration_seconds=transcript_res["duration"],
                        extra_instructions=custom_instructions
                    )

                    update_progress(1.0, f"✅ Done in {transcription_time}s!")
                    st.session_state["last_seo"] = seo_res
                    st.session_state["last_transcript"] = transcript_res
                    st.session_state["last_video_path"] = selected_video_info["path"]
                    st.session_state["last_video_name"] = selected_video_info["name"]

                except Exception as ex:
                    st.error(f"❌ Error during processing: {str(ex)}")

        # Display Results if available
        if "last_seo" in st.session_state and st.session_state.get("last_video_path") == selected_video_info["path"]:
            seo = st.session_state["last_seo"]
            trans = st.session_state["last_transcript"]

            st.markdown("---")
            st.markdown("### 🏆 Generated SEO Metadata")

            res_col1, res_col2 = st.columns([1.5, 1])

            with res_col1:
                # SEO Title
                new_title = st.text_input(
                    f"📌 Optimized Video Title ({len(seo.get('title', ''))} chars)",
                    value=seo.get("title", ""),
                    key="edit_title"
                )

                # SEO Description
                new_desc = st.text_area(
                    "📄 Description with Timestamps & Chapters",
                    value=seo.get("description", ""),
                    height=240,
                    key="edit_desc"
                )

                # Tags
                new_tags = st.text_area(
                    "🏷️ Comma-Separated SEO Tags",
                    value=seo.get("tags", ""),
                    height=90,
                    key="edit_tags"
                )

                # Thumbnail Prompt
                new_thumb = st.text_area(
                    "🎨 Midjourney / DALL-E 3 Thumbnail Prompt",
                    value=seo.get("thumbnail_prompt", ""),
                    height=90,
                    key="edit_thumb"
                )

            with res_col2:
                st.markdown("##### ⚡ Quick Actions")
                
                # Auto-Rename File Button
                if st.button("🏷️ Rename Video File with Title", use_container_width=True):
                    success, new_path, msg = safe_rename_video(st.session_state["last_video_path"], new_title)
                    if success:
                        st.success(f"✅ {msg}")
                        st.session_state["last_video_path"] = new_path
                        st.session_state["last_video_name"] = Path(new_path).name
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

                # Save Metadata Files
                if st.button("💾 Export .txt & .json Cards", use_container_width=True):
                    current_seo = {
                        "title": new_title,
                        "description": new_desc,
                        "tags": new_tags,
                        "thumbnail_prompt": new_thumb,
                        "category_suggestion": seo.get("category_suggestion")
                    }
                    txt_p, json_p = export_seo_metadata(
                        st.session_state["last_video_path"],
                        current_seo,
                        trans
                    )
                    st.success(f"Saved:\n- `{Path(txt_p).name}`\n- `{Path(json_p).name}`")

                st.markdown("---")
                st.markdown("##### 📊 Video Insights")
                st.markdown(f"**Detected Language:** `{trans.get('language', 'en').upper()}`")
                st.markdown(f"**Duration:** `{int(trans.get('duration', 0)//60)}m {int(trans.get('duration', 0)%60)}s`")
                st.markdown(f"**Device Used:** `{trans.get('device_used', 'N/A')}`")
                st.markdown(f"**Category:** `{seo.get('category_suggestion', 'Science & Technology')}`")

            # Transcription Expander
            with st.expander("📜 View Full Transcription & Timestamped Breakdown"):
                st.markdown("#### Full Text")
                st.text_area("Full Transcription", value=trans.get("text", ""), height=150)
                
                st.markdown("#### Timestamped Segments")
                st.text_area("Timestamps", value=trans.get("timestamped_text", ""), height=200)


# ==============================================================================
# TAB 2: BATCH PROCESSING MODE
# ==============================================================================
with tab_batch:
    st.markdown("#### 📦 Batch Folder Processing")
    st.caption("Process an entire folder of videos sequentially: transcribe on GPU, generate SEO on Groq, and optionally rename files.")

    batch_dir = st.text_input("📁 Batch Target Folder", value=str(Path.cwd()), key="batch_folder_input")
    
    batch_videos = []
    if batch_dir and os.path.isdir(batch_dir):
        batch_videos = scan_directory_for_videos(batch_dir)

    if batch_videos:
        st.write(f"Found **{len(batch_videos)} video(s)** in folder:")
        
        # Selection options
        col_b1, col_b2 = st.columns([1, 1])
        with col_b1:
            auto_rename = st.checkbox("Automatically rename video files with generated titles", value=True)
        with col_b2:
            auto_export = st.checkbox("Automatically export companion .txt & .json metadata cards", value=True)

        batch_custom_prompt = st.text_input(
            "Batch Custom SEO Hint (Applies to all videos in batch)",
            placeholder="e.g. Include channel branding in title, target high search volume keywords."
        )

        selected_files = st.multiselect(
            "Select videos to include in this batch run",
            options=[v["path"] for v in batch_videos],
            default=[v["path"] for v in batch_videos],
            format_func=lambda p: Path(p).name
        )

        start_batch_btn = st.button("⚡ Start Batch Processing", type="primary", use_container_width=True)

        if start_batch_btn:
            if not user_groq_key:
                st.error("❌ Groq API Key is required to run batch SEO generation.")
            elif not selected_files:
                st.warning("⚠️ No videos selected for batch processing.")
            else:
                total_files = len(selected_files)
                batch_progress = st.progress(0, text="Starting batch pipeline...")
                batch_status = st.empty()
                results_table = []

                transcriber = get_transcriber(selected_model, selected_device, selected_compute_type)
                seo_engine = SEOGenerator(api_key=user_groq_key, model=groq_model)

                for idx, file_path in enumerate(selected_files):
                    file_name = Path(file_path).name
                    batch_status.markdown(f"**Processing ({idx+1}/{total_files}):** `{file_name}`...")
                    
                    try:
                        # Transcribe
                        trans_data = transcriber.transcribe(file_path)
                        
                        # Generate SEO
                        seo_data = seo_engine.generate_seo(
                            filename=file_name,
                            timestamped_transcript=trans_data["timestamped_text"],
                            video_duration_seconds=trans_data["duration"],
                            extra_instructions=batch_custom_prompt
                        )

                        final_path = file_path
                        # Auto-rename if selected
                        if auto_rename:
                            success, renamed_path, _ = safe_rename_video(file_path, seo_data["title"])
                            if success:
                                final_path = renamed_path

                        # Auto-export if selected
                        if auto_export:
                            export_seo_metadata(final_path, seo_data, trans_data)

                        results_table.append({
                            "Status": "✅ Success",
                            "Original File": file_name,
                            "Generated Title": seo_data.get("title", ""),
                            "New File": Path(final_path).name,
                        })
                    except Exception as err:
                        results_table.append({
                            "Status": "❌ Failed",
                            "Original File": file_name,
                            "Generated Title": str(err),
                            "New File": file_name,
                        })

                    batch_progress.progress((idx + 1) / total_files, text=f"Finished {idx+1}/{total_files} videos")

                batch_status.success(f"🎉 Batch processing completed for {total_files} video(s)!")
                st.dataframe(results_table, use_container_width=True)

    else:
        st.info("ℹ️ Enter a valid folder path containing video files to begin batch processing.")
