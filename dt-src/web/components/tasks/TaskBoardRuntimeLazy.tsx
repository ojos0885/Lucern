"use client";

import dynamic from "next/dynamic";

const TaskBoardRuntimeLazy = dynamic(() => import("./TaskBoardRuntime"), {
  ssr: false,
});

export default TaskBoardRuntimeLazy;
