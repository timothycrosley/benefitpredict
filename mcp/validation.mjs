export const round2 = (n) => (Number.isFinite(n) ? Math.round((n + Number.EPSILON) * 100) / 100 : null);

/**
 * Lightweight, strict JSON Schema validator for MCP tool arguments.
 * Enforces required fields, additionalProperties: false, types, enums, numeric bounds,
 * and array/string length limits before any tool executes.
 */
export function validateArgs(schema, value, path = "arguments") {
  if (!schema || typeof schema !== "object") return;
  if (schema.type === "object") {
    if (value === null || typeof value !== "object" || Array.isArray(value)) {
      throw new Error(`${path} must be an object.`);
    }
    const props = schema.properties || {};
    for (const req of schema.required || []) {
      if (value[req] === undefined || value[req] === null) {
        throw new Error(`Missing required parameter "${req}".`);
      }
    }
    if (schema.additionalProperties === false) {
      for (const k of Object.keys(value)) {
        if (!Object.hasOwn(props, k)) {
          throw new Error(`Unknown parameter "${k}" in ${path}.`);
        }
      }
    }
    for (const [k, v] of Object.entries(value)) {
      if (v === undefined) continue;
      if (Object.hasOwn(props, k)) validateArgs(props[k], v, k);
    }
    return;
  }

  if (schema.type === "array") {
    if (!Array.isArray(value)) throw new Error(`${path} must be an array.`);
    if (schema.minItems != null && value.length < schema.minItems) {
      throw new Error(`${path} must have at least ${schema.minItems} item(s).`);
    }
    if (schema.maxItems != null && value.length > schema.maxItems) {
      throw new Error(`${path} must have at most ${schema.maxItems} item(s).`);
    }
    if (schema.items) {
      for (let i = 0; i < value.length; i++) {
        validateArgs(schema.items, value[i], `${path}[${i}]`);
      }
    }
    return;
  }

  if (schema.type === "string") {
    if (typeof value !== "string") throw new Error(`${path} must be a string.`);
    if (schema.minLength != null && value.length < schema.minLength) {
      throw new Error(`${path} must be at least ${schema.minLength} characters.`);
    }
    if (schema.maxLength != null && value.length > schema.maxLength) {
      throw new Error(`${path} must be at most ${schema.maxLength} characters.`);
    }
  } else if (schema.type === "integer") {
    if (typeof value !== "number" || !Number.isInteger(value)) {
      throw new Error(`${path} must be an integer.`);
    }
  } else if (schema.type === "number") {
    if (typeof value !== "number" || !Number.isFinite(value)) {
      throw new Error(`${path} must be a finite number.`);
    }
  } else if (schema.type === "boolean") {
    if (typeof value !== "boolean") throw new Error(`${path} must be a boolean.`);
  }

  if (schema.enum && !schema.enum.includes(value)) {
    throw new Error(`${path} must be one of: ${schema.enum.join(", ")}.`);
  }
  if (typeof value === "number") {
    if (schema.minimum != null && value < schema.minimum) {
      throw new Error(`${path} must be >= ${schema.minimum}.`);
    }
    if (schema.maximum != null && value > schema.maximum) {
      throw new Error(`${path} must be <= ${schema.maximum}.`);
    }
  }
}

export function medianOf(nums) {
  if (!nums.length) return null;
  const s = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : round2((s[mid - 1] + s[mid]) / 2);
}

export function percentile(sorted, p) {
  if (!sorted.length) return null;
  const idx = (sorted.length - 1) * p;
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  return round2(sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo));
}
