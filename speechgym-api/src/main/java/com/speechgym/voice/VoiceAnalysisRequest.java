package com.speechgym.voice;


/*
 * @app.post("/analyze", response_model=AnalysisResponse,response_model_by_alias=True)
 * async def analyze(
 * session_id: str = Form(...),
 * audio: UploadFile = File(...),
 * whisper_json: UploadFile = File(...),
 * ):
 */


public record VoiceAnalysisRequest(
    String sessionId,
    String filename,
    String contentType,
    byte[] audioBytes,
    byte[] whisperJsonBytes
) {
}
