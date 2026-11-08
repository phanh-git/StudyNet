package com.gr1.studynet_backend;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class StudynetBackendApplication {

	public static void main(String[] args) {
		SpringApplication.run(StudynetBackendApplication.class, args);
	}

}
