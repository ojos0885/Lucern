"use client";
import {useCallback,useEffect,useRef,useState} from "react";
import {useRouter} from "next/navigation";
import {Captions, ListVideo} from "lucide-react";
import {getVideoSeries,getChineseTrack,openVideoStudy,type ChineseTrack,type VideoSeries} from "@/lib/reading-workspace-api";
import {videoStudyRoute} from "@/lib/learning-routes";
import {bilibiliEpisodeUrl, bilibiliVideoIdAndPart, youtubeVideoId} from "@/lib/reading-video-sources";
import {useVideoLearningText} from "@/hooks/useVideoLearningText";
import {useReadingStudioCopy} from "@/hooks/useReadingStudioCopy";

const button="inline-flex min-h-9 items-center gap-2 rounded-lg px-2.5 text-sm font-medium hover:bg-[var(--muted)] disabled:opacity-50";

function formatTemplate(template:string, values:Record<string, string|number>) {
  return Object.entries(values).reduce((out, [key, value]) => out.replaceAll(`{{${key}}}`, String(value)), template);
}

function unavailableReasonKey(reason:string|null|undefined) {
  if (reason==="private") return "reason_private";
  if (reason==="deleted") return "reason_deleted";
  if (reason==="restricted") return "reason_restricted";
  return "unavailable_lesson";
}

function seriesCountBadge(series:VideoSeries|null) {
  if (!series?.items.length) return "";
  if (series.expected && series.expected > series.items.length) {
    return ` · ${series.items.length}/${series.expected}`;
  }
  return ` · ${series.items.length}`;
}

function seriesBannerMessage(series:VideoSeries|null, text:(key:string)=>string) {
  if (!series) return "";
  if (series.status==="stale" || series.stale) return text("cached_series");
  if (series.status==="unavailable") return text("series_unreachable");
  if (series.status==="partial" || (series.id && !series.complete)) {
    const received = series.received || series.items.length;
    if (series.expected && series.expected > 0) {
      return formatTemplate(text("partial_progress"), { received, expected: series.expected });
    }
    return formatTemplate(text("partial_unknown"), { received });
  }
  return "";
}

export function VideoCourseTools({id,video,revision,locator,time,source}: {id:string;video:string;revision:number;locator:number;time:number;source:string}) {
  const text=useVideoLearningText(),studioCopy=useReadingStudioCopy(),router=useRouter();
  const [series,setSeries]=useState<VideoSeries|null>(null),[open,setOpen]=useState(false),[link,setLink]=useState("");
  const [pending,setPending]=useState(false),[error,setError]=useState(""),[switching,setSwitching]=useState(false);
  const [enabled,setEnabled]=useState(true),[track,setTrack]=useState<ChineseTrack|null>(null),[paid,setPaid]=useState(false),[failed,setFailed]=useState(false);
  const [captionAttempt,setCaptionAttempt]=useState(0);
  const retryLocator=useRef<number|null>(null);
  const [lookupAttempt,setLookupAttempt]=useState(0);
  const change=useRef(false),alive=useRef(true),read=useRef<AbortController|null>(null),activeItemRef=useRef<HTMLButtonElement|null>(null);
  const fetchSeries=useCallback(async(playlist:string,refresh=false)=>{
    read.current?.abort();const abort=new AbortController();read.current=abort;setPending(true);setError("");
    try{const result=await getVideoSeries(id,playlist,refresh,abort.signal);if(!abort.signal.aborted)setSeries(result);}
    catch{if(!abort.signal.aborted)setError("series_failed");}finally{if(!abort.signal.aborted)setPending(false);}
  },[id]);
  useEffect(()=>{
    alive.current=true;const list=new URLSearchParams(location.search).get("list")||"";
    void fetchSeries(list);
    return ()=>{alive.current=false;read.current?.abort();};
  },[fetchSeries]);
  useEffect(()=>{
    if(open && series?.items.length) activeItemRef.current?.scrollIntoView?.({block:"nearest"});
  },[open,series?.items.length,video]);
  const go=useCallback(async(url:string,title="",list="")=>{
    const isBili = Boolean(bilibiliVideoIdAndPart(url));
    if(change.current||(!youtubeVideoId(url)&&!isBili))return;change.current=true;setSwitching(true);setError("");
    try{
      const target=await openVideoStudy(url,title);
      if(alive.current)router.push(videoStudyRoute(target,0,undefined,list));
    }catch{if(alive.current)setError("switch_failed");}finally{change.current=false;if(alive.current)setSwitching(false);}
  },[router]);
  useEffect(()=>window.learningBrowser?.onLesson?.(url=>{
    const vid=youtubeVideoId(url),nextList=new URL(url).searchParams.get("list") || (series?.items.some(row=>row.id===vid)?series.id:"");
    if(vid&&vid!==video)void go(url,"",nextList);
  }),[go,series,video]);
  useEffect(()=>{
    if(!enabled)return;
    const abort=new AbortController();setFailed(false);
    void getChineseTrack(id,revision,0,false,abort.signal).then(row=>{if(!abort.signal.aborted)setTrack(row);})
      .catch(()=>{if(!abort.signal.aborted)setFailed(true);});
    return ()=>abort.abort();
  },[id,revision,enabled,lookupAttempt]);
  const originalChinese=/[\u3400-\u9fff]{2}/.test(source);
  const machineNeeded=enabled&&paid&&!originalChinese&&!!track&&track.status!=="transcription_required"&&!track.cues.length&&!track.translations[String(locator)];
  const [job,setJob]=useState(false);
  const requested=useRef("");
  useEffect(()=>{
    if(!machineNeeded || !locator || job || failed)return;
    const key=[id,revision,locator,captionAttempt].join("/");if(requested.current===key)return;
    requested.current=key;setJob(true);
    const retry=retryLocator.current===locator;
    retryLocator.current=null;
    void getChineseTrack(id,revision,locator,true,undefined,retry).then(row=>{
      if(alive.current){setTrack(row);setFailed(row.status==="retry_required");}
    })
      .catch(()=>{if(alive.current)setFailed(true);}).finally(()=>{if(alive.current)setJob(false);});
  },[machineNeeded,id,revision,locator,job,failed,captionAttempt]);
  const line=originalChinese?source:(track?.cues.find(cue=>cue.start<=time&&time<cue.end)?.text || track?.translations[String(locator)]);
  const banner=seriesBannerMessage(series,text);
  const activePosition=series?.items.find(row=>row.id===video&&row.duplicate_of==null)?.position ?? series?.items.find(row=>row.id===video)?.position;
  return <div data-video-course-tools className="mt-2">
    <div className="flex flex-wrap items-center gap-1">
      <button type="button" className={button} aria-expanded={open} onClick={()=>setOpen(!open)}><ListVideo size={16}/>{text("course_list")}{seriesCountBadge(series)}</button>
      <button type="button" className={button} aria-pressed={enabled} onClick={()=>setEnabled(!enabled)}><Captions size={16}/>{text("chinese_captions")}</button>
    </div>
    {enabled&&<div data-zh-caption className="my-1 border-l-2 border-[var(--primary)] px-3 py-1 text-base leading-7">
      {line ? (
        <div className="space-y-0.5">
          <p>{line}</p>
          <p className="text-[11px] leading-4 text-[var(--muted-foreground)]">
            {originalChinese || track?.display_source === "native_zh" || track?.display_source === "local_whisper" || (!track?.display_source && (track?.cues.length ?? 0) > 0)
              ? studioCopy("captions_native")
              : studioCopy("captions_machine")}
          </p>
        </div>
      ) : (failed ? <><span>{text("captions_failed")}</span> <button type="button" className="text-sm underline" onClick={()=>{retryLocator.current=paid?locator:null;setFailed(false);if(paid&&track)setCaptionAttempt(v=>v+1);else setLookupAttempt(v=>v+1);}}>{text("retry")}</button></> :
        !track ? <span className="text-sm text-[var(--muted-foreground)]">{text("loading_caption")}</span> :
        track.status==="transcription_required" ? <span className="text-sm">{text("caption_needs_transcript")}</span> :
        track.cues.length ? <span className="text-sm text-[var(--muted-foreground)]">{text("caption_gap")}</span> :
        paid ? <span className="text-sm">{text("translating")}</span> :
        <button type="button" className="text-left text-sm underline underline-offset-4" onClick={()=>setPaid(true)}>{text("enable_paid_captions")}</button>)}
    </div>}
    {open&&<div className="my-2 rounded-lg border border-[var(--border)] p-3" data-video-series>
      <div className="flex items-center gap-2"><span className="min-w-0 flex-1 text-sm font-semibold">{series?.title||text("course_list")}</span>
      {(series?.id || series?.status==="unavailable")&&<button type="button" className={button} disabled={pending} onClick={()=>void fetchSeries(series?.id||"",true)}>{text(series?.status==="unavailable"?"retry":"refresh_list")}</button>}</div>
      {pending&&<p role="status" className="text-sm">{text("loading_series")}</p>}
      {banner&&<p role="status" className="mt-1 text-sm text-[var(--muted-foreground)]">{banner}</p>}
      {series?.id && series.membership_confirmed===false && <p role="status" className="mt-1 text-sm text-[var(--muted-foreground)]">{text("membership_unconfirmed")}</p>}
      {series?.status==="ambiguous" && (series.candidates?.length ?? 0) > 0 && (
        <div className="my-2 space-y-1.5" data-video-candidates>
          <p className="text-sm font-medium">{text("choose_course")}</p>
          <div className="flex flex-wrap gap-1.5">
            {(series.candidates ?? []).map(candidate => (
              <button key={candidate.id} type="button" className={`${button} border border-[var(--border)]`} disabled={pending} onClick={()=>void fetchSeries(candidate.id)}>
                {candidate.title || candidate.id}
              </button>
            ))}
          </div>
        </div>
      )}
      {series?.items.length ? <ol className="my-2 max-h-64 overflow-y-auto overscroll-contain">{series.items.map(row=>{
        const active = row.id === video && row.position === activePosition;
        const reasonTag = !row.available ? text(unavailableReasonKey(row.unavailable_reason)) : "";
        const titleText = row.available ? row.title : (row.title || text("unavailable_lesson"));
        const episodeHref = row.id.startsWith("BV") || series.id.startsWith("BV")
          ? bilibiliEpisodeUrl(series.id.startsWith("BV") ? series.id : row.id.split("?")[0], row.position)
          : "https://www.youtube.com/watch?v=" + row.id;
        return <li key={`${row.position}-${row.id}`}>
          <button
            ref={active ? activeItemRef : undefined}
            type="button"
            aria-current={active ? "true" : undefined}
            disabled={!row.available || switching || row.id === video}
            className="flex min-h-9 w-full items-baseline gap-2.5 rounded px-2 py-1 text-left text-sm hover:bg-[var(--muted)] aria-[current=true]:bg-[var(--muted)] aria-[current=true]:font-semibold disabled:opacity-60"
            onClick={()=>void go(episodeHref, row.title, series.id)}
          >
            <span className="w-6 shrink-0 text-right tabular-nums text-[var(--muted-foreground)]">{row.position}</span>
            <span className="min-w-0 flex-1 truncate">{titleText}</span>
            {row.duplicate_of != null && <span className="shrink-0 rounded bg-[var(--muted)] px-1.5 py-0.5 text-[11px] text-[var(--muted-foreground)]">{formatTemplate(text("duplicate_of"), { position: row.duplicate_of })}</span>}
            {!row.available && reasonTag && reasonTag !== titleText && <span className="shrink-0 rounded bg-[var(--muted)] px-1.5 py-0.5 text-[11px] text-[var(--muted-foreground)]">{reasonTag}</span>}
          </button>
        </li>;
      })}</ol> : !pending && series?.status!=="ambiguous" && series?.status!=="unavailable" && <p className="my-2 text-sm text-[var(--muted-foreground)]">{text("series_hint")}</p>}
      <form className="flex flex-wrap gap-2" onSubmit={e=>{e.preventDefault();void fetchSeries(link.trim(),true);}}>
        <input className="min-w-[120px] flex-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-sm" value={link} onChange={e=>setLink(e.target.value)} aria-label={text("playlist_address")} placeholder={text("playlist_address")}/>
        <button type="submit" className={button} disabled={!link.trim()||pending}>{text("load_list")}</button>
      </form>
    </div>}
    {error&&<p role="status" className="mt-1 text-sm">{text(error)}</p>}
  </div>;
}

