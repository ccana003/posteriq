let previewUrl;
const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const selectedFile = document.getElementById("selectedFile");
const fileName = document.getElementById("fileName");
const fileSize = document.getElementById("fileSize");
const removeFile = document.getElementById("removeFile");
const reviewButton = document.getElementById("reviewButton");
const posterPreview = document.getElementById("posterPreview");
const posterCanvas = document.getElementById("posterCanvas");
const posterHighlights = document.getElementById("posterHighlights");
const posterLocationStatus = document.getElementById("posterLocationStatus");

const analysisStatus = document.getElementById("analysisStatus");
const statusTitle = document.getElementById("statusTitle");
const statusMessage = document.getElementById("statusMessage");
const errorMessage = document.getElementById("errorMessage");

const resultsSection = document.getElementById("resultsSection");
const resultsTitle = document.getElementById("resultsTitle");
const posterPanelTitle = document.getElementById("posterPanelTitle");
const reviewOverview = document.getElementById("reviewOverview");
const reviewStrengths = document.getElementById("reviewStrengths");
const reviewPriorities = document.getElementById("reviewPriorities");
const findingsList = document.getElementById("findingsList");
const findingCount = document.getElementById("findingCount");
const categoryFilters = document.getElementById("categoryFilters");
const newReviewButton = document.getElementById("newReviewButton");
const sampleReviewButton =
    document.getElementById("sampleReviewButton");

const MAX_FILE_SIZE = 25 * 1024 * 1024;

let currentFile = null;
let currentReview = null;
let currentPosterId = null;
const posterMockup = new PosterMockup();


/* =========================================================
   FILE HELPERS
========================================================= */

function formatFileSize(bytes) {
    if (bytes < 1024) {
        return `${bytes} bytes`;
    }

    if (bytes < 1024 * 1024) {
        return `${(bytes / 1024).toFixed(1)} KB`;
    }

    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}


function formatCategory(category) {
    const labels = {
        scientific_content: "Scientific content",
        statistics: "Statistics",
        visual_design: "Visual design",
        readability: "Readability",
        accessibility: "Accessibility",
        required_elements: "Required elements"
    };

    return labels[category] || category || "Feedback";
}


function showError(message) {
    errorMessage.textContent = message;
    errorMessage.classList.remove("hidden");
}


function clearError() {
    errorMessage.textContent = "";
    errorMessage.classList.add("hidden");
}


function setStatus(title, message) {
    statusTitle.textContent = title;
    statusMessage.textContent = message;
    analysisStatus.classList.remove("hidden");
}


function clearStatus() {
    analysisStatus.classList.add("hidden");
}


function resetFile() {
    currentFile = null;
    fileInput.value = "";

    selectedFile.classList.add("hidden");

    fileName.textContent = "";
    fileSize.textContent = "";

    reviewButton.disabled = true;

    clearError();
    clearStatus();
}


function resetReview() {
    currentReview = null;
    currentPosterId = null;
    posterMockup.reset();
    if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = null;
        posterPreview.removeAttribute("src");
    }

    reviewOverview.textContent = "";
    reviewStrengths.innerHTML = "";
    reviewPriorities.innerHTML = "";
    findingsList.innerHTML = "";
    findingCount.textContent = "";

    resultsSection.classList.add("hidden");

    document
        .querySelectorAll(".filter-button")
        .forEach((button) => {
            button.classList.toggle(
                "active",
                button.dataset.category === "all"
            );
        });
}


function selectFile(file) {
    clearError();
    clearStatus();
    resetReview();

    if (!file) {
        return;
    }

    const isPdf =
        file.type === "application/pdf" ||
        file.name.toLowerCase().endsWith(".pdf");

    if (!isPdf) {
        resetFile();
        showError("PosterIQ currently accepts PDF files only.");
        return;
    }

    if (file.size > MAX_FILE_SIZE) {
        resetFile();
        showError("The selected PDF exceeds the 25 MB upload limit.");
        return;
    }

    currentFile = file;

    fileName.textContent = file.name;
    fileSize.textContent = formatFileSize(file.size);

    selectedFile.classList.remove("hidden");
    reviewButton.disabled = false;
}


/* =========================================================
   FILE SELECTION
========================================================= */

dropZone.addEventListener("click", () => {
    fileInput.click();
});


dropZone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput.click();
    }
});


fileInput.addEventListener("change", () => {
    selectFile(fileInput.files[0]);
});


dropZone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropZone.classList.add("drag-over");
});


dropZone.addEventListener("dragleave", () => {
    dropZone.classList.remove("drag-over");
});


dropZone.addEventListener("drop", (event) => {
    event.preventDefault();

    dropZone.classList.remove("drag-over");

    const file = event.dataTransfer.files[0];

    selectFile(file);
});


removeFile.addEventListener("click", () => {
    resetFile();
    resetReview();
});


/* =========================================================
   API
========================================================= */

async function uploadPoster() {
    const formData = new FormData();

    formData.append("file", currentFile);

    const response = await PosterAccount.request(
        `/posters`,
        {
            method: "POST",
            body: formData
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            data.error || "PosterIQ could not upload the poster."
        );
    }

    return data;
}


async function reviewPoster(posterId) {
    const response = await PosterAccount.request(
        `/posters/${posterId}/review`,
        {
            method: "POST"
        }
    );

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            data.error || "PosterIQ could not review the poster."
        );
    }

    return data;
}

/* =========================================================
   POSTER PREVIEW
========================================================= */

async function loadPosterPreview(posterId) {
    currentPosterId = posterId;

    posterHighlights.innerHTML = "";

    posterLocationStatus.textContent =
        "Poster preview";

    const response = await PosterAccount.request(`/posters/${posterId}/preview`);
    if (!response.ok) throw new Error("The poster preview could not be loaded.");
    previewUrl = URL.createObjectURL(await response.blob());
    posterPreview.src = previewUrl;
}

function showFindingLocation(finding, card) {
    posterMockup.showOriginal();
    posterHighlights.innerHTML = "";

    document
        .querySelectorAll(".finding-card")
        .forEach(item => item.classList.remove("finding-card-active"));

    if (card) {
        card.classList.add("finding-card-active");
    }

    const locations =
        finding?.evidence?.locations || [];

    const page =
        currentReview?.poster_layout?.pages?.find(
            item => item.page_number === 1
        );

    if (!locations.length || !page) {
        posterLocationStatus.textContent =
            "No specific poster location is available for this feedback.";
        return;
    }

    locations
        .filter(location => location.page_number === 1)
        .forEach(location => {
            const polygon = location.polygon || [];

            if (polygon.length < 8) {
                return;
            }

            const xValues = [];
            const yValues = [];

            for (let i = 0; i < polygon.length; i += 2) {
                xValues.push(polygon[i]);
                yValues.push(polygon[i + 1]);
            }

            const left =
                (Math.min(...xValues) / page.width) * 100;

            const top =
                (Math.min(...yValues) / page.height) * 100;

            const width =
                ((Math.max(...xValues) - Math.min(...xValues)) /
                    page.width) * 100;

            const height =
                ((Math.max(...yValues) - Math.min(...yValues)) /
                    page.height) * 100;

            const highlight =
                document.createElement("div");

            highlight.className =
                "poster-highlight";

            highlight.style.left = `${left}%`;
            highlight.style.top = `${top}%`;
            highlight.style.width = `${width}%`;
            highlight.style.height = `${height}%`;

            posterHighlights.appendChild(highlight);
        });

    posterLocationStatus.textContent =
        finding.evidence.section
            ? `Showing location: ${finding.evidence.section}`
            : "Showing related location on poster";

    posterPanelIntoView();
}


function posterPanelIntoView() {
    if (window.innerWidth <= 850) {
        document
            .querySelector(".poster-panel")
            ?.scrollIntoView({
                behavior: "smooth",
                block: "start"
            });
    }
}

/* =========================================================
   SUMMARY
========================================================= */

function createSummaryItem(text) {
    const item = document.createElement("p");

    item.className = "summary-item";
    item.textContent = text;

    return item;
}


function renderSummary(summary) {
    reviewOverview.textContent =
        summary?.overview || "Poster review completed.";

    reviewStrengths.innerHTML = "";
    reviewPriorities.innerHTML = "";
    const limitations = document.getElementById("assessmentLimitations");
    limitations.replaceChildren();
    limitations.classList.toggle("hidden", !summary?.assessment_limitations?.length);
    if (summary?.assessment_limitations?.length) {
        const label = document.createElement("strong");
        label.textContent = "What could not be assessed confidently";
        limitations.appendChild(label);
        summary.assessment_limitations.forEach(text => limitations.appendChild(createSummaryItem(text)));
    }

    const strengths = summary?.strengths || [];
    const priorities = summary?.top_priorities || [];

    if (strengths.length === 0) {
        reviewStrengths.appendChild(
            createSummaryItem(
                "No specific strengths were returned."
            )
        );
    } else {
        strengths.forEach((strength) => {
            reviewStrengths.appendChild(
                createSummaryItem(strength)
            );
        });
    }

    if (priorities.length === 0) {
        reviewPriorities.appendChild(
            createSummaryItem(
                "No clear priority issues were identified."
            )
        );
    } else {
        priorities.forEach((priority) => {
            reviewPriorities.appendChild(
                createSummaryItem(priority)
            );
        });
    }
}


/* =========================================================
   FINDINGS
========================================================= */

function createFindingSection(label, text) {
    const section = document.createElement("div");
    section.className = "finding-section";

    const sectionLabel = document.createElement("div");
    sectionLabel.className = "finding-section-label";
    sectionLabel.textContent = label;

    const paragraph = document.createElement("p");
    paragraph.textContent = text;

    section.appendChild(sectionLabel);
    section.appendChild(paragraph);

    return section;
}


function createFindingCard(finding) {
    const card = document.createElement("article");

    card.className = "finding-card";
    card.dataset.category = finding.category || "";

    card.tabIndex = 0;
    card.setAttribute("role", "button");

    card.addEventListener("click", () => {
        showFindingLocation(finding, card);
    });

    card.addEventListener("keydown", (event) => {
        if (
            event.key === "Enter" ||
            event.key === " "
        ) {
            event.preventDefault();
            showFindingLocation(finding, card);
        }
    });

    const main = document.createElement("div");
    main.className = "finding-main";


    /* META */

    const meta = document.createElement("div");
    meta.className = "finding-meta";

    const category = document.createElement("span");
    category.className = "finding-category";
    category.textContent = formatCategory(finding.category);

    const priority = document.createElement("span");

    const priorityValue =
        finding.priority || "low";

    priority.className =
        `priority-badge priority-${priorityValue}`;

    priority.textContent =
        `${priorityValue} priority`;

    meta.appendChild(category);
    meta.appendChild(priority);
    if (finding.kind === "optional_refinement") {
        const optional = document.createElement("span");
        optional.className = "guidance-type general";
        optional.textContent = "Optional refinement";
        meta.appendChild(optional);
    }

    main.appendChild(meta);


    /* FINDING */

    const title = document.createElement("h4");
    title.className = "finding-title";
    title.textContent =
        finding.finding || "Poster feedback";

    main.appendChild(title);


    /* EVIDENCE */

    if (finding.evidence?.description) {
        main.appendChild(
            createFindingSection(
                "Evidence",
                finding.evidence.description
            )
        );
    }

    if (finding.impact) {
        main.appendChild(createFindingSection("Why this matters", finding.impact));
    }


    /* LOCATION */

    const locationParts = [];

    if (finding.evidence?.section) {
        locationParts.push(
            `Section: ${finding.evidence.section}`
        );
    }

    if (finding.evidence?.page_number) {
        locationParts.push(
            `Page ${finding.evidence.page_number}`
        );
    }
    

    if (locationParts.length > 0) {
        main.appendChild(
            createFindingSection(
                "Poster location",
                locationParts.join(" • ")
            )
        );
    }


    /* RECOMMENDATION */

    if (finding.recommendation) {
        main.appendChild(
            createFindingSection(
                "Recommendation",
                finding.recommendation
            )
        );
    }

    card.appendChild(main);


    /* GUIDANCE / PROVENANCE */

	const guidance = finding.guidance || {};

	const sourceArea = document.createElement("div");
	sourceArea.className = "guidance-source";

	const sourceText = document.createElement("div");
	sourceText.className = "guidance-content";

	const sourceTitle = document.createElement("strong");

	const guidanceType =
		guidance.type === "curated_standard"
			? "curated_standard"
			: "general_suggestion";


	if (guidanceType === "curated_standard") {

		sourceTitle.textContent =
			"Supported by curated guidance";

		sourceText.appendChild(sourceTitle);


		/* SOURCE + SECTION */

		const sourceMeta = document.createElement("div");
		sourceMeta.className = "guidance-meta";

		const metaParts = [];

		if (guidance.source) {
			metaParts.push(guidance.source);
		}

		if (guidance.section) {
			metaParts.push(guidance.section);
		}

		sourceMeta.textContent = metaParts.join(" • ");

		if (metaParts.length) {
			sourceText.appendChild(sourceMeta);
		}


		/* VERIFIED GUIDANCE TEXT */

		if (guidance.text) {

			const guidanceText = document.createElement("p");
			guidanceText.className = "guidance-text";
			guidanceText.textContent = guidance.text;

			sourceText.appendChild(guidanceText);
		}


		/* REFERENCE ID */

		if (guidance.reference_id) {

			const reference = document.createElement("div");
			reference.className = "guidance-reference";
			reference.textContent = guidance.reference_id;

			sourceText.appendChild(reference);
		}

	} else {

		sourceTitle.textContent =
			"General suggestion";

		sourceText.appendChild(sourceTitle);

		const generalText = document.createElement("p");
		generalText.className = "guidance-text general-guidance-text";

		generalText.textContent =
			"This recommendation is based on general poster-review principles and is not tied to a curated PosterIQ standard.";

		sourceText.appendChild(generalText);
	}


	const typeBadge = document.createElement("span");

	typeBadge.className =
		guidanceType === "curated_standard"
			? "guidance-type"
			: "guidance-type general";

	typeBadge.textContent =
		guidanceType === "curated_standard"
			? "Curated standard"
			: "General suggestion";

	sourceArea.appendChild(sourceText);
	sourceArea.appendChild(typeBadge);

	card.appendChild(sourceArea);

	return card;
	}


	function renderFindings(findings, category = "all") {
    findingsList.innerHTML = "";

    const filteredFindings =
        category === "all"
            ? findings
            : findings.filter(
                (finding) =>
                    finding.category === category
            );

    findingCount.textContent =
        `${filteredFindings.length} ${
            filteredFindings.length === 1
                ? "finding"
                : "findings"
        }`;

    if (filteredFindings.length === 0) {
        const emptyCard = document.createElement("div");

        emptyCard.className = "finding-card";

        const emptyMain = document.createElement("div");
        emptyMain.className = "finding-main";

        const emptyTitle = document.createElement("h4");
        emptyTitle.className = "finding-title";
        emptyTitle.textContent =
            category === "all" ? "No clear issues identified" : "No clear issues in this category";

        const emptyText = document.createElement("p");
        emptyText.textContent =
            "No changes are recommended where the available evidence supports leaving the poster as it is.";

        emptyText.style.color = "var(--muted)";

        emptyMain.appendChild(emptyTitle);
        emptyMain.appendChild(emptyText);

        emptyCard.appendChild(emptyMain);
        findingsList.appendChild(emptyCard);

        return;
    }

    filteredFindings.forEach((finding) => {
        findingsList.appendChild(
            createFindingCard(finding)
        );
    });
}


/* =========================================================
   COMPLETE REVIEW
========================================================= */

function renderReview(review) {
    currentReview = review;
    posterMockup.setReview(review, posterPreview.src);

    renderSummary(review.summary || {});
    renderFindings(review.findings || []);

    resultsSection.classList.remove("hidden");

    resultsSection.scrollIntoView({
        behavior: "smooth",
        block: "start"
    });
}


/* =========================================================
   FILTERS
========================================================= */

categoryFilters.addEventListener("click", (event) => {
    const button = event.target.closest(
        ".filter-button"
    );

    if (!button || !currentReview) {
        return;
    }

    document
        .querySelectorAll(".filter-button")
        .forEach((filterButton) => {
            filterButton.classList.remove("active");
        });

    button.classList.add("active");

    renderFindings(
        currentReview.findings || [],
        button.dataset.category
    );
});


/* =========================================================
   NEW REVIEW
========================================================= */

newReviewButton.addEventListener("click", () => {
    resetFile();
    resetReview();

    resultsTitle.textContent =
        "Your poster feedback";

    posterPanelTitle.textContent =
        "Your poster";

    window.scrollTo({
        top: 0,
        behavior: "smooth"
    });
});


/* =========================================================
   RUN POSTER REVIEW
========================================================= */

reviewButton.addEventListener("click", async () => {
    if (!currentFile) {
        return;
    }

    clearError();
	resetReview();

	resultsTitle.textContent =
		"Your poster feedback";

	posterPanelTitle.textContent =
		"Your poster";

	reviewButton.disabled = true;

    try {
        setStatus(
            "Uploading your poster",
            "Securely preparing the PDF for analysis."
        );

        const uploadResult = await uploadPoster();

		await loadPosterPreview(uploadResult.poster_id);

		setStatus(
			"Analyzing your poster",
            "Reviewing the content, structure, and visual presentation."
        );

        const reviewResult = await reviewPoster(
            uploadResult.poster_id
        );

        /*
         * The review is finished.
         * Remove the processing state entirely rather than
         * displaying the spinner as a completion indicator.
         */
        clearStatus();

        renderReview(reviewResult);

    } catch (error) {
        clearStatus();

        showError(
            error.message ||
            "Something went wrong while reviewing the poster."
        );

        reviewButton.disabled = false;
    }
});

/* =========================================================
   SAMPLE REVIEW
========================================================= */

sampleReviewButton.addEventListener("click", async () => {
    clearError();
    clearStatus();
    resetReview();

    try {
        sampleReviewButton.disabled = true;

        const response = await fetch(
            "samples/sample-review.json"
        );

        if (!response.ok) {
            throw new Error(
                "PosterIQ could not load the sample review."
            );
        }

        const sampleReview = await response.json();

        currentPosterId = null;

		resultsTitle.textContent =
			"Sample poster review";

		posterPanelTitle.textContent =
			"Sample poster";

		posterHighlights.innerHTML = "";

		posterLocationStatus.textContent =
			"Sample poster";

        posterPreview.src =
            "samples/sample-poster.png";

        renderReview(sampleReview);

    } catch (error) {
        showError(
            error.message ||
            "PosterIQ could not load the sample review."
        );

    } finally {
        sampleReviewButton.disabled = false;
    }
});
