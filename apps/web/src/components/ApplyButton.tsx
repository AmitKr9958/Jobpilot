"use client"

import { useState } from "react"
import { Check, AlertCircle, Shield } from "lucide-react"

interface ApplyButtonProps {
  jobId: string
  jobTitle: string
  company: string
}

export function ApplyButton({ jobId, jobTitle, company }: ApplyButtonProps) {
  const [showDialog, setShowDialog] = useState(false)

  const handleApplyClick = () => {
    setShowDialog(true)
  }

  const handleConfirmApply = () => {
    console.log("Application would be submitted:", { jobId, jobTitle, company })
    setShowDialog(false)
    alert("Application ready to submit. Review and submit manually on the company&apos;s website.")
  }

  return (
    <>
      <button
        onClick={handleApplyClick}
        className="w-full inline-flex items-center justify-center rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 transition-colors"
      >
        <Shield className="w-4 h-4 mr-2" />
        Prepare Application
      </button>

      {showDialog && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-lg shadow-lg w-full max-w-md">
            <div className="p-6">
              <h3 className="text-lg font-semibold text-slate-900 mb-2">Prepare Application for {company}</h3>
              <p className="text-sm text-slate-600 mb-4">
                This will prepare your application data for {jobTitle}. You must review and submit manually.
              </p>

              <div className="rounded-md bg-amber-50 p-4 mb-4">
                <div className="flex">
                  <AlertCircle className="h-5 w-5 text-amber-400 flex-shrink-0" />
                  <div className="ml-3">
                    <h4 className="text-sm font-medium text-amber-800">Application Preparation</h4>
                    <p className="text-sm text-amber-700 mt-1">
                      Your resume and profile information will be available for download.
                      Review all details before submitting on the company&apos;s application portal.
                    </p>
                  </div>
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-3 p-6 pt-0">
              <button
                onClick={() => setShowDialog(false)}
                className="px-4 py-2.5 text-sm font-medium text-slate-700 bg-slate-100 rounded-lg hover:bg-slate-200 focus:outline-none focus:ring-2 focus:ring-slate-500"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmApply}
                className="inline-flex items-center justify-center rounded-lg bg-green-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-green-700 focus:outline-none focus:ring-2 focus:ring-green-500"
              >
                <Check className="w-4 h-4 mr-2" />
                Continue to Application
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}