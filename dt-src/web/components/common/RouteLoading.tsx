import QuietLoading from './QuietLoading';

/** A small, stable route boundary, available before the destination chunk arrives. */
export default function RouteLoading() {
  return <div data-route-loading className="flex min-h-[50dvh] w-full items-center justify-center">
    <QuietLoading />
  </div>;
}
