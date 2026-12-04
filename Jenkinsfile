// Delivery pipeline: build every image, push it to the local registry, deploy to the k3d
// cluster, wait for the rollouts and smoke test. The nightly (timer) run also runs the
// evaluation Job and compares its result with the stored baseline.
//
// Everything real happens in scripts/ (the same scripts a person runs by hand), so this file
// only orders the stages. A failing step fails its stage and the stages after it do not run.
//
// Jenkins itself is defined in jenkins/ (image, plugins, configuration as code). It needs:
//   - the host's Docker socket (docker build / docker push),
//   - the file credential `kubeconfig` (created from a file outside the repository).
//
// The triggers below are registered by the first run, so start the first build by hand.
pipeline {
  agent any

  options {
    disableConcurrentBuilds()                       // two deploys must never overlap
    skipDefaultCheckout(true)                       // the Checkout stage does it, visibly
    timeout(time: 120, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timestamps()
  }

  triggers {
    pollSCM('H/5 * * * *')                          // a GitHub webhook cannot reach a laptop
    cron('H 3 * * *')                               // nightly; this run also evaluates
  }

  parameters {
    booleanParam(name: 'FORCE_FAIL', defaultValue: false,
                 description: 'Fail on purpose after the smoke test (shows that a failure stops the pipeline and rolls the deploy back).')
    booleanParam(name: 'RUN_EVALUATION', defaultValue: false,
                 description: 'Run the nightly evaluation stage in this build.')
  }

  environment {
    PUSH_REGISTRY = 'localhost:5000'                // the registry as the Docker daemon sees it
    NS            = 'idea-validator'
    BASE_URL      = 'http://k3d-idea-serverlb'      // the ingress, from inside the k3d network
  }

  stages {
    stage('Checkout') {
      steps {
        script {
          def scmVars = checkout scm
          env.IMAGE_TAG = scmVars.GIT_COMMIT        // every image is tagged with the commit SHA
        }
        sh 'echo "commit: $IMAGE_TAG"'
      }
    }

    stage('Build images') {
      steps {
        sh 'bash scripts/build_images.sh "$IMAGE_TAG"'
      }
    }

    stage('Push images') {
      steps {
        sh 'bash scripts/push_images.sh "$IMAGE_TAG"'
      }
    }

    stage('Deploy') {
      steps {
        // Set here and not in the environment block: a value from that block cannot be changed.
        // Set before the deploy, so a deploy that fails half way is rolled back as well.
        script { env.DEPLOYED = 'true' }
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'bash scripts/deploy.sh --no-wait "$IMAGE_TAG"'
        }
      }
    }

    stage('Wait for rollouts') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'bash scripts/deploy.sh --wait-only "$IMAGE_TAG"'
        }
      }
    }

    stage('Smoke test') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'bash scripts/smoke_test.sh'
        }
        script {
          if (params.FORCE_FAIL) {
            error('FORCE_FAIL is set: failing on purpose')
          }
        }
      }
    }

    stage('Nightly evaluation') {
      when {
        anyOf {
          triggeredBy 'TimerTrigger'
          expression { return params.RUN_EVALUATION }
        }
      }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'bash scripts/check_eval.sh --apply "$IMAGE_TAG"'
        }
      }
      post {
        always {
          archiveArtifacts artifacts: 'evaluation-result.json', allowEmptyArchive: true
        }
      }
    }
  }

  post {
    failure {
      script {
        if (env.DEPLOYED == 'true') {
          // Put back only the Deployments this run changed (see scripts/deploy.sh --rollback).
          withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
            sh 'bash scripts/deploy.sh --rollback || true'
          }
        }
      }
    }
  }
}
