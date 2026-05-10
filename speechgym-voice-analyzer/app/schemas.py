from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AudioInfo(BaseModel):
    duration_sec: float = Field(alias="duration_sec")
    sample_rate: int = Field(alias="sample_rate")
    channels: int


class Summary(BaseModel):
    overall_voice_score: int = Field(alias="overall_voice_score")
    main_strengths: list[str] = Field(default_factory=list, alias="main_strengths")
    main_risks: list[str] = Field(default_factory=list, alias="main_risks")
    short_comment: str = Field(alias="short_comment")


class MetricAggregate(BaseModel):
    mean: float | None = None
    min: float | None = None
    max: float | None = None
    band: str | None = None


class MetricPoint(BaseModel):
    time_sec: float = Field(alias="time_sec")
    start_sec: float = Field(alias="start_sec")
    end_sec: float = Field(alias="end_sec")
    value: float
    band: str
    segment_id: int = Field(alias="segment_id")


class Metric(BaseModel):
    id: str
    title: str
    unit: str
    available: bool = True
    optimal_threshold: float = Field(alias="optimal_threshold")
    higher_is_better: bool = Field(alias="higher_is_better")
    aggregate: MetricAggregate
    series: list[MetricPoint] = Field(default_factory=list)


class SegmentResult(BaseModel):
    segment_id: int = Field(alias="segment_id")
    start_sec: float = Field(alias="start_sec")
    end_sec: float = Field(alias="end_sec")
    duration_sec: float = Field(alias="duration_sec")
    used: bool
    skip_reason: str | None = Field(default=None, alias="skip_reason")
    scores: dict[str, float] = Field(default_factory=dict)


class Diagnostics(BaseModel):
    segments_total: int = Field(alias="segments_total")
    segments_used: int = Field(alias="segments_used")
    segments_skipped: int = Field(alias="segments_skipped")
    model: str
    processing_time_ms: int = Field(alias="processing_time_ms")


class AnalysisResponse(BaseModel):
    version: str = "1.0"
    session_id: str = Field(alias="session_id")
    audio: AudioInfo
    summary: Summary
    metrics: list[Metric] = Field(default_factory=list)
    segments: list[SegmentResult] = Field(default_factory=list)
    diagnostics: Diagnostics


class ErrorResponse(BaseModel):
    error: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
