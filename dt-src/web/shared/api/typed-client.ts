import type { JsonRoutes, paths } from "@/contracts/generated/api";
import { scopedUrl } from "@/lib/workspace-scope";
import { requestJson, type RequestOptions } from "./client";

type Verb = "get" | "post" | "put" | "patch" | "delete" | "head" | "options";
type Route<V extends Verb> = JsonRoutes[V];
type Operation<V extends Verb, P extends Route<V>> = V extends keyof paths[P] ? paths[P][V] : never;
type JsonContent<C> = C extends { "application/json": infer J } ? J : never;
type Success<O> = O extends { responses: infer R }
  ? { [S in keyof R]: S extends 200 | 201 | 202 | 203 | 206
      ? R[S] extends { content: infer C } ? JsonContent<C> : never
      : never }[keyof R]
  : never;
// A mapped type removes readonly from arrays while keeping fixed coordinate
// tuples intact. Inferring one element type would erase their length and order.
type MutableJson<T> = T extends object
  ? { -readonly [K in keyof T]: MutableJson<T[K]> }
  : T;
export type ResponseData<V extends Verb, P extends Route<V>> = MutableJson<Success<Operation<V, P>>>;
type Params<O, K extends string> = O extends { parameters: infer P }
  ? P extends { [F in K]?: infer T } ? Exclude<T, undefined> : never : never;
type Body<O> = O extends { requestBody?: infer B } ? NonNullable<B> extends { content: infer C } ? JsonContent<C> : never : never;
type Field<K extends string, T> = [T] extends [never] ? { [F in K]?: never }
  : {} extends T ? { [F in K]?: T } : { [F in K]: T };
type Options<O> = Omit<RequestOptions, "method" | "body"> & { workspaceId?: string }
  & Field<"path", Params<O, "path">> & Field<"query", Params<O, "query">>
  & (O extends {requestBody: unknown} ? { body: Body<O> } : { body?: Body<O> });

export function apiRequest<V extends Verb, P extends Route<V>>(
  method: V,
  route: P,
  ...args: {} extends Options<Operation<V,P>> ? [options?:Options<Operation<V,P>>] : [options:Options<Operation<V,P>>]
): Promise<ResponseData<V,P>>;
export function apiRequest(method: Verb, route: string, options: {
    path?:Record<string,string|number>;query?:Record<string,unknown>;body?:unknown;workspaceId?:string;
  } & Omit<RequestOptions,"method"|"body"> = {}): Promise<unknown> {
  const {path,query,body,headers,workspaceId,...rest}=options;
  const pathname=route.replace(/\{([^}]+)\}/g,(_placeholder,name:string)=>{
    const value=path?.[name];
    if(value==null) throw new Error(`Missing route parameter ${name}`);
    return encodeURIComponent(String(value));
  });
  const search=new URLSearchParams();
  for(const [key,value] of Object.entries(query??{})){
    for(const item of Array.isArray(value)?value:[value]){
      if(item!==undefined && item!==null)search.append(key,String(item));
    }
  }
  const requestHeaders=new Headers(headers);
  if(body!==undefined)requestHeaders.set("Content-Type","application/json");
  const suffix=search.size ? `?${search}` : "";
  return requestJson<unknown>(workspaceId===undefined?pathname+suffix:scopedUrl(pathname+suffix,workspaceId),{
    ...rest,method:method.toUpperCase(),headers:requestHeaders,
    ...(body!==undefined ? {body:JSON.stringify(body)} : {}),
  });
}
