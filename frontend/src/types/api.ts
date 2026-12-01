/**
 * Named aliases over the types GENERATED from the backend's /openapi.json
 * (`npm run gen:api`). Never hand-write response shapes here.
 */
import type { components, paths } from "./api.generated";

type S = components["schemas"];

export type { components, paths };

export type DatasetRead = S["DatasetRead"];
export type DatasetProfile = S["DatasetProfileRead"];
export type ColumnProfile = S["ColumnProfile"];
export type AnalysisRead = S["AnalysisRead"];
export type AnalysisCreate = S["AnalysisCreate"];
export type AnalysisSummary = S["AnalysisSummary"];
export type AnalysisSummaryList = S["AnalysisSummaryList"];
export type AnalysisResult = S["AnalysisResult"];
export type AnalysisPlan = S["AnalysisPlan"];

/**
 * The backend schema marks fields that have server-side defaults as required (FastAPI emits one schema for
 * input and output). Requests may omit them, so request types are deep-partial views of the generated ones.
 */
type DeepPartial<T> = T extends (infer U)[] ? U[] : T extends object ? { [K in keyof T]?: DeepPartial<T[K]> } : T;

export type RunWorkflowRequest = DeepPartial<S["RunWorkflowRequest"]>;
export type RerunRequest = DeepPartial<S["RerunRequest"]>;
export type WorkflowStatus = S["WorkflowStatusRead"];
export type StepInfo = S["StepInfo"];
export type WorkflowState = S["WorkflowState"];
export type JobRead = S["JobRead"];
export type JobList = S["JobList"];

export type FinalReport = S["FinalReport"];
export type Headline = S["Headline"];
export type ReliabilityReport = S["ReliabilityReport"];
export type ScoreComponent = S["ScoreComponent"];
export type EffectSummary = S["EffectSummary"];
export type AuditOverview = S["AuditOverview"];
export type SensitivityReport = S["SensitivityReport"];
export type DimensionSensitivity = S["DimensionSensitivity"];
export type LevelStats = S["LevelStats"];
export type SpecificationCurve = S["SpecificationCurve"];
export type CurvePoint = S["CurvePoint"];
export type ExcludedRun = S["ExcludedRun"];
export type Provenance = S["Provenance"];

export type AnalysisRun = S["AnalysisRunRead"];
export type AnalysisRunList = S["AnalysisRunList"];
export type AuditResult = S["AuditResultRead"];
export type AuditResultList = S["AuditResultList"];
export type AuditCheck = S["AuditCheck"];
export type AuditVerdict = S["AuditVerdict"];
export type Conclusion = S["Conclusion"];
export type RunStatus = S["RunStatus"];

export type OutlierStrategy = S["OutlierStrategy"];
export type StandardErrorType = S["StandardErrorType"];

export type ErrorResponse = S["ErrorResponse"];
export type ReadinessResponse = S["ReadinessResponse"];

export type AskResponse = S["AskResponse"];
export type ExecutionRead = S["ExecutionRead"];
export type QueryRerunResponse = S["QueryRerunResponse"];
export type ProvenanceGraph = S["ProvenanceGraph"];
export type GraphNode = S["GraphNode"];
export type DatasetPreview = S["DatasetPreview"];

export type ReadinessReport = S["ReadinessReport"];
export type ColumnReadiness = S["ColumnReadiness"];
export type Recommendation = S["Recommendation"];
export type ReadinessCheck = S["ReadinessCheck"];
export type TransformPreview = S["TransformPreview"];
export type TransformationRead = S["TransformationRead"];
export type ApplyResult = S["ApplyResult"];
export type BulkApplyResult = S["BulkApplyResult"];
export type RowsPage = S["RowsPage"];
export type InspectRows = S["InspectRows"];
export type TaskSpec = S["TaskSpec"];
export type ReadinessIssue = S["Issue"];
/** A transformation request body (the discriminated union is built from `kind`). */
export type TransformSpecInput = Record<string, unknown> & { kind: string };
