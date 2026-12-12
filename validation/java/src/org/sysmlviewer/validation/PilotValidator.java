/*
 * Official SysML v2 Pilot Implementation validation runner (SysML v2 Viewer).
 *
 * Drives the same validation path as the Pilot's own SysMLInteractive.validate()
 * and the Eclipse editor, but for a set of files loaded together into one
 * ResourceSet:
 *
 *   1. EMF/Xtext setup exactly as SysMLInteractive.createInstance() does it
 *      (the SysML EPackage is registered first so that the correctly configured
 *      CompositeEValidator — KerMLValidator + SysMLValidator — is used).
 *   2. Standard library loaded as library (non-input) resources, as
 *      SysMLInteractive.loadLibrary() does it.
 *   3. All input files loaded as input resources and added to the Xtext index,
 *      so cross-file (package-name based) references resolve.
 *   4. ElementUtil.transformAll (implicit relationships) is run on every input
 *      before any of them is validated, so the result does not depend on the
 *      order of the input files.
 *   5. For every input resource the language's IResourceValidator is called with
 *      CheckMode.ALL. For SysML/KerML this is KerMLResourceValidator, which runs
 *      ElementUtil.transformAll (a no-op after step 4), resolves all proxies
 *      (linking) and then runs every @Check method of the composite EValidator.
 *   6. A canary model with a known semantic violation is validated in the same
 *      JVM/ResourceSet. If the expected SysMLValidator issue is not produced,
 *      semantic validation is reported as not demonstrably executed.
 *
 * The runner never decides VALID/INVALID itself; it emits raw, phase-annotated
 * facts as JSON and the Python driver classifies them.
 *
 * Usage:
 *   java -cp <pilot-all.jar>:<classes> org.sysmlviewer.validation.PilotValidator \
 *        --library <sysml.library dir> --out <result.json> [--root <dir>] FILE...
 */
package org.sysmlviewer.validation;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EPackage;
import org.eclipse.emf.ecore.EValidator;
import org.eclipse.emf.ecore.resource.Resource;
import org.eclipse.emf.ecore.resource.ResourceSet;
import org.eclipse.emf.ecore.resource.impl.ResourceSetImpl;
import org.eclipse.xtext.diagnostics.Severity;
import org.eclipse.xtext.resource.IResourceDescription;
import org.eclipse.xtext.resource.IResourceServiceProvider;
import org.eclipse.xtext.resource.XtextResource;
import org.eclipse.xtext.resource.impl.ResourceDescriptionsData;
import org.eclipse.xtext.util.CancelIndicator;
import org.eclipse.xtext.validation.CheckMode;
import org.eclipse.xtext.validation.CompositeEValidator;
import org.eclipse.xtext.validation.IResourceValidator;
import org.eclipse.xtext.validation.Issue;
import org.omg.kerml.xtext.KerMLStandaloneSetup;
import org.omg.sysml.lang.sysml.SysMLPackage;
import org.omg.sysml.lang.sysml.util.SysMLLibraryUtil;
import org.omg.sysml.util.ElementUtil;
import org.omg.sysml.xtext.SysMLStandaloneSetup;

public final class PilotValidator {

	public static final String RUNNER_VERSION = "1.1.0";

	static final String KERNEL_LIBRARIES_DIRECTORY = "Kernel Libraries";
	static final String SYSTEMS_LIBRARY_DIRECTORY = "Systems Library";
	static final String DOMAIN_LIBRARIES_DIRECTORY = "Domain Libraries";

	/**
	 * Known-invalid canary models: {name, source, expected issue code prefix}.
	 * "semantic": an attribute usage typed by a part definition violates the
	 *   SysMLValidator constraint validateAttributeUsageType.
	 * "linking": a reference to a non-existent type must yield an Xtext linking error.
	 */
	static final String[][] CANARIES = {
		{ "semantic",
		  "package ViewerValidationCanarySemantic__ {\n"
		  + "    part def CanaryPart;\n"
		  + "    attribute canaryAttribute : CanaryPart;\n"
		  + "}\n",
		  "validateAttributeUsageType" },
		{ "linking",
		  "package ViewerValidationCanaryLinking__ {\n"
		  + "    part canaryPart : ViewerValidationCanaryUndefinedType__;\n"
		  + "}\n",
		  "org.eclipse.xtext.diagnostics.Diagnostic.Linking" },
	};

	private final Map<String, Object> out = new LinkedHashMap<>();
	private final List<Map<String, Object>> phases = new ArrayList<>();
	private ResourceSet resourceSet;
	private ResourceDescriptionsData index;

	public static void main(String[] args) {
		String library = null;
		String outPath = null;
		String root = null;
		List<String> inputs = new ArrayList<>();
		for (int i = 0; i < args.length; i++) {
			switch (args[i]) {
			case "--library": library = args[++i]; break;
			case "--out": outPath = args[++i]; break;
			case "--root": root = args[++i]; break;
			default: inputs.add(args[i]);
			}
		}
		PilotValidator runner = new PilotValidator();
		int code = runner.run(library, root, inputs);
		try {
			runner.write(outPath);
		} catch (IOException e) {
			e.printStackTrace();
			System.exit(70);
		}
		System.exit(code);
	}

	/** Returns 0 if every phase completed (regardless of model validity), 3 otherwise. */
	int run(String library, String root, List<String> inputs) {
		out.put("runner", "org.sysmlviewer.validation.PilotValidator");
		out.put("runnerVersion", RUNNER_VERSION);
		out.put("javaVersion", System.getProperty("java.version"));
		out.put("javaVendor", System.getProperty("java.vendor"));
		out.put("javaRuntime", System.getProperty("java.runtime.version"));
		out.put("osName", System.getProperty("os.name"));
		out.put("checkMode", "CheckMode.ALL");
		out.put("phases", phases);
		Path rootPath = root == null ? null : Paths.get(root).toAbsolutePath().normalize();

		if (library == null || inputs.isEmpty()) {
			phase("arguments", false, "usage: --library DIR --out FILE [--root DIR] FILE...", null);
			return 3;
		}

		// 1. setup
		try {
			EPackage.Registry.INSTANCE.put(SysMLPackage.eNS_URI, SysMLPackage.eINSTANCE);
			KerMLStandaloneSetup.doSetup();
			new SysMLStandaloneSetup().createInjectorAndDoEMFRegistration();
			resourceSet = new ResourceSetImpl();
			resourceSet.getLoadOptions().put(XtextResource.OPTION_ENCODING, "UTF-8");
			index = new ResourceDescriptionsData(new ArrayList<>());
			ResourceDescriptionsData.ResourceSetAdapter.installResourceDescriptionsData(resourceSet, index);
			Map<String, Object> details = new LinkedHashMap<>();
			details.put("registeredEValidators", describeValidators());
			details.put("sysmlPackageNsUri", SysMLPackage.eNS_URI);
			phase("setup", true, null, details);
		} catch (Throwable t) {
			phase("setup", false, stackTrace(t), null);
			return 3;
		}

		// 2. standard library
		try {
			File libDir = new File(library).getAbsoluteFile();
			if (!libDir.isDirectory()) {
				phase("library", false, "library directory not found: " + library, null);
				return 3;
			}
			String libPath = libDir.getPath().endsWith(File.separator) ? libDir.getPath() : libDir.getPath() + File.separator;
			SysMLLibraryUtil.setModelLibraryDirectory(libPath);
			List<Resource> libs = new ArrayList<>();
			readAll(new File(libDir, KERNEL_LIBRARIES_DIRECTORY), ".kerml", libs);
			readAll(new File(libDir, SYSTEMS_LIBRARY_DIRECTORY), ".sysml", libs);
			readAll(new File(libDir, DOMAIN_LIBRARIES_DIRECTORY), ".sysml", libs);
			int libErrors = 0;
			List<String> libErrorFiles = new ArrayList<>();
			for (Resource r : libs) {
				if (!r.getErrors().isEmpty()) {
					libErrors += r.getErrors().size();
					libErrorFiles.add(libDir.toPath().relativize(Paths.get(r.getURI().toFileString())).toString());
				}
			}
			Map<String, Object> details = new LinkedHashMap<>();
			details.put("resourceCount", libs.size());
			details.put("parseErrorCount", libErrors);
			details.put("filesWithParseErrors", libErrorFiles);
			boolean ok = !libs.isEmpty() && libErrors == 0;
			phase("library", ok, ok ? null : (libs.isEmpty() ? "no library resources found" : "library has parse errors"), details);
			if (!ok) {
				return 3;
			}
		} catch (Throwable t) {
			phase("library", false, stackTrace(t), null);
			return 3;
		}

		// 3. input files (all loaded before any validation so cross-file references resolve)
		List<Resource> inputResources = new ArrayList<>();
		List<Map<String, Object>> files = new ArrayList<>();
		out.put("files", files);
		boolean loadOk = true;
		for (String input : inputs) {
			Map<String, Object> f = new LinkedHashMap<>();
			Path p = Paths.get(input).toAbsolutePath().normalize();
			f.put("path", displayPath(p, rootPath));
			files.add(f);
			try {
				if (!Files.isRegularFile(p)) {
					throw new IOException("input file not found: " + input);
				}
				Resource r = resourceSet.getResource(URI.createFileURI(p.toString()), true);
				addToIndex(r);
				inputResources.add(r);
				f.put("loaded", true);
			} catch (Throwable t) {
				f.put("loaded", false);
				f.put("exception", stackTrace(t));
				loadOk = false;
			}
		}
		phase("load-inputs", loadOk, loadOk ? null : "one or more input files could not be loaded", null);
		if (!loadOk) {
			return 3;
		}

		// 4. transform every input before validating any of them. KerMLResourceValidator
		//    runs ElementUtil.transformAll on the resource it validates, which adds the
		//    implicit relationships (implied specializations, featurings, ...) of that
		//    resource only. Validating resource-by-resource would let a check in one file
		//    see another input either transformed or not depending on whether that file
		//    was validated earlier, so results would depend on the order of the inputs.
		//    transformAll is idempotent, so the validator's own call becomes a no-op.
		try {
			for (Resource r : inputResources) {
				ElementUtil.transformAll(r, false);
			}
			phase("transform-inputs", true, null, null);
		} catch (Throwable t) {
			phase("transform-inputs", false, stackTrace(t), null);
			return 3;
		}

		// 5. validation (syntax + linking + semantic) for each input
		boolean validateOk = true;
		for (int i = 0; i < inputResources.size(); i++) {
			Resource r = inputResources.get(i);
			Map<String, Object> f = files.get(i);
			try {
				List<Issue> issues = validate(r);
				f.put("validated", true);
				f.put("issues", issuesToJson(issues, rootPath));
			} catch (Throwable t) {
				f.put("validated", false);
				f.put("exception", stackTrace(t));
				validateOk = false;
			}
		}
		phase("validate", validateOk, validateOk ? null : "validator threw for one or more inputs", null);

		// 6. canaries: prove that linking and semantic (@Check) validation run in this
		//    configuration. They are validated after the inputs, so they cannot affect them.
		boolean canariesOk = true;
		List<Map<String, Object>> canaries = new ArrayList<>();
		out.put("canaries", canaries);
		for (String[] spec : CANARIES) {
			Map<String, Object> canary = new LinkedHashMap<>();
			canary.put("name", spec[0]);
			canary.put("source", spec[1]);
			canary.put("expectedCodePrefix", spec[2]);
			boolean passed = false;
			try {
				Resource c = resourceSet.createResource(URI.createURI("synthetic:/canary-" + spec[0] + ".sysml"));
				c.load(new ByteArrayInputStream(spec[1].getBytes(StandardCharsets.UTF_8)), resourceSet.getLoadOptions());
				List<Issue> issues = validate(c);
				canary.put("issues", issuesToJson(issues, rootPath));
				for (Issue issue : issues) {
					if (issue.getSeverity() == Severity.ERROR && issue.getCode() != null
							&& issue.getCode().startsWith(spec[2])) {
						passed = true;
					}
				}
				c.unload();
				resourceSet.getResources().remove(c);
			} catch (Throwable t) {
				canary.put("exception", stackTrace(t));
			}
			canary.put("passed", passed);
			canaries.add(canary);
			canariesOk &= passed;
		}
		phase("canary", canariesOk, canariesOk ? null : "an expected canary issue was not reported", null);

		return validateOk && canariesOk ? 0 : 3;
	}

	private List<Issue> validate(Resource r) {
		IResourceServiceProvider rsp = IResourceServiceProvider.Registry.INSTANCE.getResourceServiceProvider(r.getURI());
		IResourceValidator validator = rsp.getResourceValidator();
		List<Issue> issues = validator.validate(r, CheckMode.ALL, CancelIndicator.NullImpl);
		return issues == null ? Collections.emptyList() : issues;
	}

	private void readAll(File file, String extension, List<Resource> acc) {
		if (file.isDirectory()) {
			File[] nested = file.listFiles();
			if (nested == null) {
				return;
			}
			java.util.Arrays.sort(nested);
			for (File n : nested) {
				readAll(n, extension, acc);
			}
		} else if (file.getPath().endsWith(extension)) {
			Resource r = resourceSet.getResource(URI.createFileURI(file.getAbsolutePath()), true);
			addToIndex(r);
			acc.add(r);
		}
	}

	private void addToIndex(Resource resource) {
		URI uri = resource.getURI();
		IResourceDescription.Manager manager = IResourceServiceProvider.Registry.INSTANCE
				.getResourceServiceProvider(uri).getResourceDescriptionManager();
		index.addDescription(uri, manager.getResourceDescription(resource));
	}

	private static List<String> describeValidators() {
		List<String> names = new ArrayList<>();
		Object v = EValidator.Registry.INSTANCE.get(SysMLPackage.eINSTANCE);
		if (v instanceof CompositeEValidator) {
			for (CompositeEValidator.EValidatorEqualitySupport s : ((CompositeEValidator) v).getContents()) {
				names.add(s.getDelegate().getClass().getName());
			}
		} else if (v != null) {
			names.add(v.getClass().getName());
		}
		return names;
	}

	private static List<Map<String, Object>> issuesToJson(List<Issue> issues, Path rootPath) {
		List<Map<String, Object>> list = new ArrayList<>();
		for (Issue issue : issues) {
			Map<String, Object> m = new LinkedHashMap<>();
			m.put("severity", String.valueOf(issue.getSeverity()));
			m.put("checkType", String.valueOf(issue.getType()));
			m.put("syntaxError", issue.isSyntaxError());
			m.put("code", issue.getCode());
			m.put("message", issue.getMessage());
			m.put("line", issue.getLineNumber());
			m.put("column", issue.getColumn());
			m.put("lineEnd", issue.getLineNumberEnd());
			m.put("columnEnd", issue.getColumnEnd());
			m.put("offset", issue.getOffset());
			m.put("length", issue.getLength());
			URI u = issue.getUriToProblem();
			m.put("uriFragment", u == null ? null : u.fragment());
			list.add(m);
		}
		return list;
	}

	private static String displayPath(Path p, Path root) {
		if (root != null && p.startsWith(root)) {
			return root.relativize(p).toString().replace(File.separatorChar, '/');
		}
		return p.getFileName().toString();
	}

	private void phase(String name, boolean completed, String error, Map<String, Object> details) {
		Map<String, Object> m = new LinkedHashMap<>();
		m.put("name", name);
		m.put("completed", completed);
		if (error != null) {
			m.put("error", error);
		}
		if (details != null) {
			m.put("details", details);
		}
		phases.add(m);
	}

	private static String stackTrace(Throwable t) {
		StringWriter sw = new StringWriter();
		t.printStackTrace(new PrintWriter(sw));
		return sw.toString();
	}

	private void write(String outPath) throws IOException {
		StringBuilder sb = new StringBuilder();
		Json.write(out, sb, 0);
		sb.append('\n');
		if (outPath == null) {
			Writer w = new OutputStreamWriter(System.out, StandardCharsets.UTF_8);
			w.write(sb.toString());
			w.flush();
		} else {
			Files.write(Paths.get(outPath), sb.toString().getBytes(StandardCharsets.UTF_8));
		}
	}

	/** Minimal JSON writer (no external dependency beyond the Pilot jar). */
	static final class Json {
		static void write(Object o, StringBuilder sb, int indent) {
			if (o == null) {
				sb.append("null");
			} else if (o instanceof Boolean || o instanceof Integer || o instanceof Long) {
				sb.append(o);
			} else if (o instanceof Map) {
				Map<?, ?> m = (Map<?, ?>) o;
				if (m.isEmpty()) { sb.append("{}"); return; }
				sb.append("{\n");
				int i = 0;
				for (Map.Entry<?, ?> e : m.entrySet()) {
					pad(sb, indent + 1);
					string(String.valueOf(e.getKey()), sb);
					sb.append(": ");
					write(e.getValue(), sb, indent + 1);
					sb.append(++i < m.size() ? ",\n" : "\n");
				}
				pad(sb, indent);
				sb.append('}');
			} else if (o instanceof List) {
				List<?> l = (List<?>) o;
				if (l.isEmpty()) { sb.append("[]"); return; }
				sb.append("[\n");
				for (int i = 0; i < l.size(); i++) {
					pad(sb, indent + 1);
					write(l.get(i), sb, indent + 1);
					sb.append(i + 1 < l.size() ? ",\n" : "\n");
				}
				pad(sb, indent);
				sb.append(']');
			} else {
				string(String.valueOf(o), sb);
			}
		}

		static void pad(StringBuilder sb, int n) {
			for (int i = 0; i < n; i++) sb.append("  ");
		}

		static void string(String s, StringBuilder sb) {
			sb.append('"');
			for (int i = 0; i < s.length(); i++) {
				char c = s.charAt(i);
				switch (c) {
				case '"': sb.append("\\\""); break;
				case '\\': sb.append("\\\\"); break;
				case '\n': sb.append("\\n"); break;
				case '\r': sb.append("\\r"); break;
				case '\t': sb.append("\\t"); break;
				default:
					if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
					else sb.append(c);
				}
			}
			sb.append('"');
		}
	}
}
