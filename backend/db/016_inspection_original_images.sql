CREATE TABLE inspection_original_images (
    job_id bigint NOT NULL REFERENCES inspection_image_results(job_id) ON DELETE CASCADE,
    position integer NOT NULL,
    content_type text NOT NULL,
    content bytea NOT NULL,
    PRIMARY KEY (job_id, position)
);
