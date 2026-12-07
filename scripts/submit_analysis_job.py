from agentic_data_analyst.job_service import JobService


def main():

    question = input("Enter your question: ").strip()

    if not question:
        print("Question cannot be empty.")
        return

    service = JobService()

    submission = service.submit(question)

    print("Analysis accepted.")
    print(f"Analysis ID: {submission.analysis_id}")
    print(f"Status: {submission.status}")


if __name__ == "__main__":
    main()